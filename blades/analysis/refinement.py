"""Offline Blades drive, filter phase, thermal tracking and tolerance checks."""
from pathlib import Path
import re
import tempfile

import numpy as np

from board import WORK, ROOT, configure, prepare, run, save, onset
from fixture import FIT


def drive(path, model, cv, fold, source):
    deck = configure(path, False, 0)
    line = 'XIC4D input tia gaincv v2164 mincv=-0.9'
    if model == 'core':
        cell = f'mode supply negative ssmcore {FIT}\nRmode supply mode 6200'
        deck += """
.include spice/models/ssm-core.lib
.global supply negative
Vcc supply 0 12
Vee negative 0 -12
"""
    elif model == 'soft':
        # Earlier overload hypothesis, extending only the CV range like IC4D.
        cell = 'vca_trial'
        deck += (ROOT/'spice/models/vca-trial.lib').read_text().replace('max(-.66,', 'max(-.9,')
    else:
        cell = 'v2164 mincv=-0.9'
    if deck.count(line) != 1:
        raise ValueError('Check IC4D')
    deck = deck.replace(line, 'Vsense current tia 0\nXIC4D input current gaincv '+cell)
    return deck + f"""
.options method=gear
Vin raw 0 {source}
Vcv cv 0 {cv or 0}
Xd raw cv pos neg drive drive1 drive=1 fold={fold} jack={int(cv is not None)}
"""


def overload(path):
    for cv in (None, 5):
        for model in ('nominal', 'soft', 'core'):
            deck = drive(path, model, cv, 1, 0)
            x, i, tia, clip, out = run(path, deck, 'dc Vin -5 5 .001\nwrdata measure.dat '
                'i(v.xd.vsense) v(xd.tia) v(xd.clip) v(drive)')
            mid = len(x)//2
            for peak in (.01, .1, .5, 1, 2, 5):
                n = round(peak*1000)
                delta = (i[mid+n]-i[mid-n])/2
                yield [cv or 'normal', model, peak, delta*1e3, delta*30000/peak,
                       max(abs(tia[mid-n]), abs(tia[mid+n])), clip[mid+n], out[mid+n], out[mid-n]]


def phase(path):
    # Measure IC16 current relative to the driving voltage with the board's
    # input compensation and virtual ground. Include the resonance return.
    for setting in (100, 440, 1000, 4000, 10000, 18000):
        for cell, gain, r in [('frequency', 2*np.pi*setting*30000*220e-12, 30000),
                              ('resonance', .05, 15000)]:
            for model in ('core', 'soft'):
                deck = f"""
.include spice/models/ssm-core.lib
.include spice/models/vca-trial.lib
Vpos vp 0 12
Vneg vn 0 -12
Rmode vp mode 680k
Vin raw 0 dc 0 ac 1
Rin raw input {r}
Rc input bypass 510
Cc bypass 0 560p
Vctrl ctrl 0 {-.66*np.log10(gain)}
Vout out 0 0
Xcell input out ctrl {('mode vp vn ssmcore '+FIT) if model == 'core' else 'vca_trial'}
"""
                for hz in sorted({setting, 10000}):
                    f, a, b = run(path, deck, f'ac lin 3 1 {2*hz-1}\nwrdata measure.dat i(Vout)')
                    h = (a+1j*b)*r
                    np.testing.assert_allclose(f[1], hz)
                    yield [cell, model, setting, hz, gain, abs(h[0]), 20*np.log10(abs(h[1]/h[0])),
                           np.angle(h[1], deg=True)]


def thermal(path):
    # Same die for IC4A and D. Compare with the voltage held at its 27 C
    # operating point. Isolate the gain law from amplifier/diode drift.
    devices = path/'spice/models/analog.lib'
    for temp in (10, 26, 27, 28, 45):
        deck = configure(path, False, 0)
        k = 3.488765*300.15/(273.15+temp)
        devices.write_text(devices.read_text().replace('3.488765', str(k)))
        for cv in (None, 5, 10):
            circuit = deck + f"""
Vcv cv 0 {cv or 0}
Vin raw 0 0
Xd raw cv pos neg out drive1 drive=1 fold=0 jack={int(cv is not None)}
Xpitch neg 0 pre fc cutoff
Xres neg 0 rc resonance
Xm raw 0 0 pos neg 0 mode morph knob=.75
Xroute 0 raw 0 pos neg 0 normal main routing knob=.65
Rload normal 0 30k
"""
            _, control, fc, rc, ma, rq = run(path, circuit,
                'dc Vin 0 .002 .001\nwrdata measure.dat v(xd.gaincv) v(fc) v(rc) v(xm.a) v(xroute.q)')
            request = 100/62 + (cv/5 if cv else 1/2.2) - .01
            held = -3.02*np.log(request)/3.488765
            yield [temp, cv or 'normal', control[0], np.exp(-k*max(-.9, control[0])),
                   np.exp(-k*max(-.9, held)), np.exp(-k*fc[0])/(2*np.pi*30000*220e-12),
                   np.exp(-k*rc[0]), np.exp(-k*ma[0]), np.exp(-k*rq[0])]
    configure(path, False, 0)


def spread(path):
    rng = np.random.default_rng(2164)
    original = configure(path, False, 0)
    for sample in range(97):
        def scale(match):
            tol = .001 if match[1].startswith('R11 ') else .01
            factor = 1 + rng.uniform(-tol, tol) if sample else 1
            return match[1]+str(float(match[2])*factor)+match[3]
        deck, count = re.subn(r'^((?:R131|R132|R110|R115|R122|R142|C62|C63|R27|R41|R11|R21|R32|R22|R182) \S+ \S+ )([\d.]+)([a-z]+)$',
                              scale, original, flags=re.M)
        if count != 15:
            raise ValueError(count)
        freq, threshold = onset(path, deck, 18000)
        _, cv = run(path, deck+'Vin raw 0 0\nXd raw 0 pos neg out drive1 drive=1 fold=0 jack=0\n',
                    'dc Vin 0 .002 .001\nwrdata measure.dat v(xd.gaincv)')
        yield [sample, freq, threshold, np.exp(-3.488765*cv[0])]


def tones(path):
    for model in ('nominal', 'soft', 'core'):
        for case in ('sine', 'pair', 'mod', 'offset'):
            deck = drive(path, model, 'sin(3 2 3k)' if case == 'mod' else None,
                         1, 'sin(0 5 1k)')
            if case == 'offset':
                deck = drive(path, model, 'sin(3 2 2.5k)', 1, 'sin(0 5 1k)')
            if case == 'pair':
                deck = deck.replace('Vin raw 0 sin(0 5 1k)',
                                    'Vin raw mid sin(0 2.5 4k)\nVtwo mid 0 sin(0 2.5 5k)')
            bins = {'sine': [2, 4, 6], 'pair': [8, 6, 12], 'mod': [2, 4, 8], 'offset': [2, 3, 7]}[case]
            def measure(step):
                t, y = run(path, deck, f'tran .5u 4m 0 {step}u\nlinearize v(drive)\nwrdata measure.dat v(drive)')
                np.testing.assert_allclose(t[-1], .004, atol=1e-9)
                spec = np.fft.rfft(y[-4001:-1])*np.sqrt(2)/4000
                return abs(spec[bins])
            fine = measure(.1)
            np.testing.assert_allclose(fine, measure(.2), atol=.0002, rtol=.005)
            yield [model, case, *fine]


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        path = Path(folder)
        prepare(path, False)
        save('refine-overload', 'cv,model,input_peak_V,odd_mA,gain,max_tia_V,clip_V,fold_pos_V,fold_neg_V',
             list(overload(path)))
        save('refine-phase', 'cell,model,setting_Hz,probe_Hz,target,gain_1Hz,relative_dB,phase_deg', list(phase(path)))
        save('refine-thermal', 'C,cv,control_V,closed_gain,frozen_gain,ideal_cutoff_Hz,res_gain,morph_gain,main_gain', list(thermal(path)))
        rows = list(spread(path))
        save('refine-spread', 'sample,crossing_Hz,onset_V,drive_gain', rows)
        print(np.percentile(np.array(rows[1:])[:, 1:], [5, 50, 95], axis=0))
        save('refine-tones', 'model,case,carrier_rms,product1_rms,product2_rms', list(tones(path)))
