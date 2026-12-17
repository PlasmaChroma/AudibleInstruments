"""Compare audio sidebands of finite-depth Blades CV patches with ngspice."""
import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from validate import ROOT, WORK, RATES, core, db, model_library, render, signal, spice

# 10 ms coherent windows. Keep the first two sidebands clear of DC and
# carrier harmonics. Select the sign of the lower sideband by frequency.
CARRIER = 1100
CASES = [(control, knob, freq, depth)
         for control, knob in [('routing', .5), ('routing', .8), ('mode', .25),
                               ('mode', .5), ('drive', .25), ('drive', .5),
                               ('pitch', .5), ('resonance', .5)]
         for freq, depth in [(1700, .5), (5300, 1.5), (11300, .5)]]


CASES += [(name, pos, 7700, .8) for name, pos in
          [('mode', .7), ('routing', .65), ('drive', .35), ('pitch', .5), ('resonance', .5)]]


def circuit(control, knob, freq, depth):
    port = lambda name: 'cv' if control == name else '0'
    pos = lambda name, default: knob if control == name else default
    vf = core.voltage(2000*2*np.pi*core.RC)
    # Bias translation retains C90/C91 and nominal VCA loading while
    # setting exactly the same resting port voltages as the DSP.
    trim = 2500 * (.3 / (.66*np.log10(2)) - 1)
    bias = 5*.5*30/(44.2+2.5)*2500/(2500+trim)
    return model_library() + f"""
.include spice/subcircuits/control.lib
Vin raw 0 sin(0 .1 {CARRIER})
Vcv cv 0 sin(0 {depth} {freq})
Xfc neg {port('pitch')} pre fc cutoff knob=.5 trim={trim}
Xrc neg {port('resonance')} rc resonance knob=.5
Bf freq 0 V={{v(fc)+{vf-bias}}}
Br res 0 V={{v(rc)+{.45-.5/1.025}}}
Xd raw {port('drive')} pos neg driven drive1 drive={pos('drive',.43)} fold=0 jack={int(control=='drive')}
Xf driven freq res hp bp lp filter1
Xm hp bp lp pos neg {port('mode')} out morph knob={pos('mode',0)}
Xr raw out 0 pos neg {port('routing')} normal main routing knob={pos('routing',0)}
Rload normal 0 30k
"""


def spectrum(y, freq):
    bins = [CARRIER, freq-CARRIER, freq+CARRIER]
    return 2*abs(np.fft.rfft(y)[np.array(bins)//100])/len(y)


def simulate(case):
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        path = Path(folder)
        (path/'spice').symlink_to(ROOT/'spice')
        deck = circuit(*case)
        def run(step):
            t, y = spice(path, deck, f'tran 1u 20m 0 {step}u\nlinearize v(main)\nwrdata measure.dat v(main)')
            np.testing.assert_allclose(t[-1], .02)
            return spectrum(y[-10001:-1], case[2])
        a, b = run(.5), run(.25)
        np.testing.assert_allclose(a, b, rtol=.005, atol=1e-6)
        print(case, flush=True)
        return b


def measure(path, case, rate):
    control, knob, freq, depth = case
    t = np.arange(rate//10)/rate
    cv = depth*np.sin(2*np.pi*freq*t)
    frame = np.column_stack((signal(len(t)), np.zeros((len(t), 3))))
    frame[:, 0] = .1*np.sin(2*np.pi*CARRIER*t)
    frame[:, 1], frame[:, 13], frame[:, 15] = 2000, 1, 5/2.2
    if control == 'routing':
        frame[:, 12], frame[:, 17] = knob, cv
    elif control == 'mode':
        frame[:, 3], frame[:, 16] = knob, cv
    elif control == 'drive':
        frame[:, 4], frame[:, 15] = knob, cv
    elif control == 'pitch':
        frame[:, 1] *= 2**cv
    elif control == 'resonance':
        frame[:, 2] += .2*cv
    return spectrum(render(path, frame, rate, -3)[2, -(rate//100):], freq)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', type=int, default=4)
    parser.add_argument('--write', action='store_true')
    parser.add_argument('--reuse', action='store_true')
    parser.add_argument('--baseline', action='store_true',
                        help='compile the pre-refinement module from commit 6b21671')
    args = parser.parse_args()
    WORK.mkdir(exist_ok=True)
    target = ROOT/'reference' if args.write else WORK
    ref = 'modulation-spice.csv'
    if args.reuse:
        with (ROOT/'reference'/ref).open() as f:
            data = list(csv.reader(f))[1:]
        if [tuple(row[:4]) for row in data] != [tuple(map(str, c)) for c in CASES]:
            raise ValueError('Reference cases changed. Regenerate the SPICE sweep.')
        refs = np.array([row[4:] for row in data], dtype=float)
    else:
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            refs = list(pool.map(simulate, CASES))
        with (target/ref).open('w', newline='') as f:
            writer = csv.writer(f, lineterminator='\n')
            writer.writerow('control,knob,Hz,depth_V,carrier_V,lower_V,upper_V'.split(','))
            for case, values in zip(CASES, refs):
                writer.writerow([*case, *values])
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        path = Path(folder)
        probe = ROOT/'tests/probe.cpp'
        if args.baseline:
            for name in ('Blades/engine.hpp', 'Blades/drive_table.inc', 'Shelves/aafilter.hpp', 'Shelves/sos.hpp'):
                out = path/'src'/name
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(subprocess.check_output(['git', 'show', '6b21671:src/'+name], cwd=ROOT))
            source = path/'probe.cpp'
            source.write_text(probe.read_text().replace('../../src/', 'src/'))
            probe = source
        subprocess.run(['g++', '-O3', '-std=c++11', '-DBLADES_MODULATION_ONLY', probe, '-o', path/'probe'], check=True)
        filename = 'modulation-before.csv' if args.baseline else 'modulation.csv'
        errors = {}
        with (target/filename).open('w', newline='') as f:
            writer = csv.writer(f, lineterminator='\n')
            writer.writerow('control,knob,Hz,depth_V,rate,carrier_dB_error,lower_dB_error,upper_dB_error'.split(','))
            for case, reference in zip(CASES, refs):
                for rate in RATES:
                    err = db(measure(path, case, rate)/reference)
                    writer.writerow([*case, rate, *np.round(err, 5)])
                    errors.setdefault(case[0], []).extend(abs(err[1:]))
        for name, values in errors.items():
            print(f'{name:12} mean {np.mean(values):.3f} dB, max {max(values):.3f} dB')
        if not args.baseline and any(not np.isfinite(v).all() or max(v)>1 for v in errors.values()):
            raise ValueError('First sideband magnitude error exceeds the 1 dB regression guard')


if __name__ == '__main__':
    main()
