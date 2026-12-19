"""Blades control loading, relative tuning and routing trim experiments."""
from pathlib import Path
import re
import tempfile

import numpy as np

from board import ROOT, WORK, prepare, save, configure, run
from validate import core, spice

OCT = .66*np.log10(2)
TRIM = 2500*(.3/OCT-1)
FMAX = 1/(2*np.pi*core.RC)


def pot(k):
    # R86/R87 as a Thevenin source into R156/R158 at virtual ground.
    return 5*(1-k)*30000/(44200+10000*k*(1-k))


def pitch(path, k, second, link, a=TRIM, b=TRIM):
    deck = f""".include spice/subcircuits/shift.lib
Vn neg 0 -5
Vin in 0 0
Xone neg in 0 0 pre1 fc1 tuning trim={a} knob={k}
Xtwo neg 0 0 pre1 pre2 fc2 tuning trim={b} knob={second} second=1 link={link}
"""
    cv, pre, first, other = spice(path, deck,
        'dc Vin -1 1 .5\nwrdata measure.dat v(pre1) v(fc1) v(fc2)')
    # With SW1 disconnected from P3, R62 and R54 still load the first rectifier.
    floor = 0 if link else -5/(1+118700*(1/30000+1/(a+2500)))
    target = np.maximum(floor, pot(k)-.3*cv)
    np.testing.assert_allclose(pre, target, atol=.0006)
    np.testing.assert_allclose(first, target*2500/(2500+a), atol=.0006)
    delta = pot(second)-link*5*30000/88700
    expected = np.maximum(0, link*target+delta)*2500/(2500+b)
    np.testing.assert_allclose(other, expected, atol=.001)
    return first, other


def controls(path):
    for k in np.linspace(0, 1, 9):
        first, second = pitch(path, k, k, 0)
        np.testing.assert_allclose(first[2], second[2], atol=.00015)
        hz = FMAX*10**(-first[2]/.66)
        bp = [core.response(path, 'corrected', hz, .15, n)[0] for n in (301, 601)]
        np.testing.assert_allclose(*bp, rtol=.00001)
        yield [k, 8*(18000/8)**k, first[2], hz, bp[1], pot(k)/.3]


def offsets(path):
    lo, hi = 0., 1.
    for _ in range(40):
        mid = (lo+hi)/2
        if pot(mid) > 5*30000/88700:
            lo = mid
        else:
            hi = mid
    for k in (0, .25, .5, .75, 1):
        for second in (.5, mid):
            first, other = pitch(path, k, second, 1)
            offset = 12*(first-other)/OCT
            if second == mid:
                assert max(abs(offset)) < .03
            yield [k, second, *offset]


def trims(path):
    reference, _ = pitch(path, .5, .5, 1)
    # Solve the ideal divider equations to find two illustrative compromises.
    noon = 2500*((pot(.5)/(.66*np.log10(FMAX/np.sqrt(8*18000))))-1)
    unison = (TRIM+2500)*(2-5*30000/88700/pot(.5))-2500
    for r in (0.001, 500, noon, 1000, unison, TRIM, 1500, 2000):
        first, other = pitch(path, .5, .5, 1, r, r)
        _, mismatch = pitch(path, .5, .5, 1, TRIM, r)
        yield [r, (first[0]-first[-1])*600/OCT, FMAX*10**(-first[2]/.66),
               12*(first[2]-other[2])/OCT, *list(12*(reference-mismatch)[::2]/OCT)]


def corners(path, port=5000, ground_tap=False):
    load = port/2
    trim = TRIM*port/5000
    # Same CV on both independent channels. In SHIFT only J11 is driven.
    for ti in (False, True):
        amps = configure(path, ti, 0)
        if not ti:
            amps = 'Vn neg 0 -5\n'
        ctrl = (ROOT/'spice/subcircuits/shift.lib').read_text()
        assert ctrl.count('port 0 5k') == 2
        ctrl = ctrl.replace('port 0 5k', f'port 0 {port}')
        if ground_tap:
            # Hypothetical SW1 common at the R54/R62 tap, grounded when off.
            original = 'R63 inv 0 {100k+'
            assert ctrl.count(original) == 1
            ctrl = ctrl.replace(original, 'Rground tap 0 {1m+')
        if ti:
            ctrl = re.sub(r'^XIC19([AB] \S+ \S+) (\S+) opa167x$',
                          r'XIC19\1 vcc vee \2 TL074', ctrl, flags=re.M)
            assert ctrl.count(' TL074') == 2
        for link, k, isolate in [(0, .5, False), (1, .5, False), (0, 1, False),
                                 (1, 1, False), (0, 1, True)]:
            circuit = ctrl.replace('R62 prev tap 30k', 'R62 prev tap 1T') if isolate else ctrl
            deck = amps+circuit+f"""
Vin in 0 0
Xone neg in 0 0 pre1 fc1 tuning trim={trim} knob={k}
Xtwo neg {'0' if link else 'in'} 0 pre1 pre2 fc2 tuning trim={trim} knob={k} second=1 link={link}
"""
            runs = []
            for start, stop, step in [(-1, 1, .5), (1, -1, -.25)]:
                runs.append(run(path, deck, f'dc Vin {start} {stop} {step}\n'
                                'wrdata measure.dat v(fc1) v(fc2)'))
            np.testing.assert_allclose(runs[0], runs[1][:, ::-2], atol=1e-5)
            for cv, x, y in runs[0].T:
                if k == 1 and cv > 0:
                    assert abs(y) < .0001
                    if link or isolate or ground_tap:
                        assert abs(x) < .0001
                    else:
                        np.testing.assert_allclose(x, -5*load/(trim+load) /
                            (1+118700*(1/30000+1/(trim+load))), atol=.0001)
                yield ['TI' if ti else 'bounded', link, k, int(isolate), cv, x, y,
                       12*(x-y)/OCT, FMAX*10**(-x/.66), FMAX*10**(-y/.66)]


def switch_comparison(path, limits):
    trials = list(corners(path, ground_tap=True))
    assert len(trials) == len(limits)
    for original, trial in zip(limits, trials):
        assert original[:5] == trial[:5]
        model, link, knob, isolate, cv = original[:5]
        if isolate:
            continue
        if link or knob == .5:
            np.testing.assert_allclose(original[5:7], trial[5:7], atol=1e-5)
        yield [model, link, knob, cv, *original[5:7], *trial[5:7]]


def audible(path, limits):
    # Pass the TI control results into the nominal corrected filter bench.
    # Restore the simple op-amp library here after the TI control sweep.
    configure(path, False, 0)
    for model, link, k, isolate, cv, _, _, _, f1, f2 in limits:
        if model != 'TI' or link or isolate or k != 1 or cv != 1:
            continue
        for gain in (.5, .15):
            for ch, hz in enumerate([f1, f2], 1):
                bp = [core.response(path, 'corrected', hz, gain, n)[0] for n in (301, 601)]
                np.testing.assert_allclose(*bp, rtol=.00001)
                freq, lr, li = core.run(path, 'corrected', hz, gain,
                    'ac lin 21 10000 20000\nwrdata response.dat v(lp)')
                for i in (0, 10, 16, 20):
                    yield [ch, gain, hz, bp[1], freq[i], 20*np.log10(abs(lr[i]+1j*li[i]))]


def routing(path):
    # Drive each leg independently. The normal sees R34 into virtual ground.
    for knob in (0, .5, 1):
        for a, b in [(1000, 1000), (.001, 1000), (2000, 1000), (1000, .001), (1000, 2000)]:
            columns = []
            for i in range(3):
                sources = ['0']*3
                sources[i] = 'src'
                deck = f""".include spice/subcircuits/mix.lib
Vp pos 0 5
Vn neg 0 -5
Vin src 0 dc 0 ac 1
Xr {' '.join(sources)} pos neg 0 normal main routing knob={knob} trim1={a} trim2={b}
Rload normal 0 30k
"""
                f, nr, ni, mr, mi = spice(path, deck,
                    'ac lin 3 1 8200\nwrdata measure.dat v(normal) v(main)')
                columns.append([nr+1j*ni, mr+1j*mi])
            raw, one, two = np.array(columns)
            np.testing.assert_allclose((raw[0]+one[0])[0], 30/31*31000/(30000+a), atol=.0002)
            # At full CCW, the two unwanted legs null near the unity trims.
            if knob == 0:
                np.testing.assert_allclose(two[1,0], 31000/(30000+b)-1, atol=.0002)
                np.testing.assert_allclose(one[0,0], 30/31*(31000/(30000+a)-1), atol=.0002)
            for j in (0, 2):
                hz = f[j]
                gains = (raw[0,j], one[0,j], one[1,j], two[1,j])
                yield [knob, a, b, hz, *[x for z in gains for x in (z.real, z.imag)]]


if __name__ == '__main__':
    WORK.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        path = Path(tmp)
        prepare(path, True)
        save('cal-pitch', 'knob,rack_Hz,control_V,ideal_Hz,bp_Hz,ideal_clamp_voct', list(controls(path)))
        save('cal-shift', 'knob1,knob2,st_minus1,st_minus_half,st_zero,st_plus_half,st_plus1',
             list(offsets(path)))
        save('cal-trims', 'trim_ohm,cents_per_V,noon_Hz,matched_st,R195_minus1_st,R195_zero_st,R195_plus1_st',
             list(trims(path)))
        save('cal-routing', 'knob,R198_ohm,R139_ohm,Hz,raw_normal_re,raw_normal_im,one_normal_re,one_normal_im,'
             'one_main_re,one_main_im,two_main_re,two_main_im', list(routing(path)))
        limits = list(corners(path))
        save('cal-switch', 'amplifier,link,knob,cv_V,pcb1_V,pcb2_V,grounded1_V,grounded2_V',
             list(switch_comparison(path, limits)))
        loads = []
        for port in (4500, 5000, 5500):
            for row in (limits if port == 5000 else corners(path, port)):
                model, link, k, isolate, cv, x, y, st, f1, f2 = row
                if model == 'TI' and not isolate and not link and cv == 1 and k == 1:
                    loads.append([port, TRIM*port/5000, x, y, st, f1, f2])
        assert len(loads) == 3
        save('cal-load', 'port_ohm,trim_ohm,fc1_V,fc2_V,delta_st,ideal1_Hz,ideal2_Hz', loads)
        save('cal-limits', 'amplifier,link,knob,R62_open,cv_V,fc1_V,fc2_V,delta_st,ideal1_Hz,ideal2_Hz',
             limits)
        edge = list(audible(path, limits))
        assert len(edge) == 16
        save('cal-edge', 'channel,return_gain,ideal_Hz,bp_Hz,probe_Hz,lp_dB', edge)
