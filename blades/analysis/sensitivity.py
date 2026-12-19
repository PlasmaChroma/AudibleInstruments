"""Bound selected passive errors and test modeled temperature and overload behavior."""
import argparse
import csv
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import numpy as np

from validate import ROOT, WORK, core, model_library, spice, render, signal
from drive import simulate, vendor_deck


def passives(path):
    # Hold the VCA gains and active devices fixed. Sweep both 1% limits
    # independently, then the two extremes of the ideal frequency product.
    names = ['R131', 'R132', 'R110', 'R115', 'C62', 'C63', 'R122', 'R142']
    deck = model_library() + f"""Vin input 0 dc 0 ac 1
Vf freq 0 {core.voltage(1000*2*np.pi*core.RC)}
Vr res 0 {core.voltage(.15)}
Xf input freq res hp bp lp filter1
"""
    def run(scales):
        circuit = deck
        for key, factor in scales.items():
            pattern = rf'^({key} \S+ \S+ )([0-9.]+)([pk])$'
            circuit, count = re.subn(pattern, lambda m: m[1]+str(float(m[2])*factor)+m[3],
                                     circuit, flags=re.M)
            if count != 1:
                raise ValueError(key)
        f, re_bp, im_bp = spice(path, circuit, 'ac lin 801 900 1100\nwrdata measure.dat v(bp)')
        inv = 1/(re_bp+1j*im_bp)
        if not inv.imag[0] < 0 < inv.imag[-1]:
            raise ValueError('Missing crossing')
        hz = np.interp(0., inv.imag, f)
        return hz, np.interp(hz, f, inv.real)

    nominal, d = run({})
    yield ['nominal', 0, nominal, 0, d]
    for name in names + ['frequency_corner']:
        for direction in (-1, 1):
            scales = {name: 1+direction*.01} if name in names else {
                key: 1+direction*(.01 if key=='R115' else -.01) for key in names[:6]}
            hz, damping = run(scales)
            yield [name, direction, hz, 1200*np.log2(hz/nominal), damping]


def ambient():
    for temp in (10, 27, 45):
        dc, wave = simulate(1, 1, None, vendor=vendor_deck(True), temperature=temp)
        yield [temp, -dc[-1,3], dc[-1,-1], np.std(wave[-1501:-1])]


def unbounded(devices):
    """Reproduce the original integrator windup for comparison only."""
    legacy, count = re.subn(r'^Bstop pole .*\n', '', devices, flags=re.M)
    if count != 1:
        raise ValueError('Check amplifier clamp')
    return legacy


def recovery(path):
    # Sustained DC carrier, gated into cutoff by patched drive CV.
    # Separately measure the response to a large bipolar audio step.
    model = path/'spice/models/analog.lib'
    original = model.read_text()
    for test in ('gate', 'overload', 'gate_bounded', 'overload_bounded'):
        gate = test.startswith('gate')
        # Preserve the original case names in reference/recovery.csv.
        model.write_text(original if test.endswith('_bounded') else unbounded(original))
        audio = '.2' if gate else 'pwl(0 0 1m 0 1.001m 15 2m 15 2.001m -15 3m -15 3.001m 0)'
        cv = 'pwl(0 0 1m 0 1.001m -5 3m -5 3.001m 0)' if gate else '0'
        deck = model_library() + f"""Vin raw 0 {audio}
Vcv cv 0 {cv}
Xd raw cv pos neg drive drive1 drive=.43 fold=0 jack={int(gate)}
Vf freq 0 {core.voltage(2000*2*np.pi*core.RC)}
Vr res 0 .45
Xf drive freq res hp bp lp filter1
Xm hp bp lp pos neg 0 out morph knob=0
"""
        def stats(t, y):
            # Last sample more than 1% of the driven peak from the final level.
            level = np.mean(y[t>.009])
            peak = np.max(abs(y[(t>.0015)&(t<.003)]-level))
            active = t[(t>=.003)&(abs(y-level)>.01*peak)]
            if peak < .01 or len(active)==0 or active[-1]>.009:
                raise ValueError((test,peak,active[-1:]))
            return np.max(abs(y)), (active[-1]-.003)*1e6
        def ref(step):
            t, y, pole = spice(path, deck, f'tran 1u 10m 0 {step}u\nlinearize v(out) v(xd.xic2b.pole)\nwrdata measure.dat v(out) v(xd.xic2b.pole)')
            return (*stats(t, y), np.max(abs(pole)))
        base = ref(.25)
        np.testing.assert_allclose(base, ref(.5), rtol=.01)
        for rate in (48000, 96000, 192000):
            t = np.arange(rate//100)/rate
            f = np.column_stack((signal(len(t)), np.zeros((len(t),3))))
            f[:, 1] = 2000
            f[:, 0] = .2 if gate else np.interp(t,[0,.001,.001001,.002,.002001,.003,.003001],[0,0,15,15,-15,-15,0])
            f[:, 15] = np.interp(t,[0,.001,.001001,.003,.003001],[0,0,-5,-5,0]) if gate else 5/2.2
            yield [test, rate, *base, *stats(t,render(path, f, rate, -3)[0])]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    WORK.mkdir(exist_ok=True)
    target = ROOT/'reference' if args.write else WORK
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        path = Path(folder)
        shutil.copytree(ROOT/'spice', path/'spice')
        subprocess.run(['g++','-O3','-std=c++11',ROOT/'tests/probe.cpp','-o',path/'probe'], check=True)
        for name, header, rows in [
            ('passives','case,direction,frequency_Hz,cents,damping',passives(path)),
            ('temperature','deg_C,clip_at_5V,fold_at_5V,fold_rms_V',ambient()),
            ('recovery','case,rate,ref_peak_V,ref_settle_us,opamp_internal_peak_V,dsp_peak_V,dsp_settle_us',recovery(path))]:
            data = list(rows)
            with (target/f'{name}.csv').open('w', newline='') as f:
                writer = csv.writer(f, lineterminator='\n')
                writer.writerow(header.split(','))
                for row in data:
                    writer.writerow([f'{x:.9g}' if isinstance(x,float) else x for x in row])


if __name__ == '__main__':
    main()
