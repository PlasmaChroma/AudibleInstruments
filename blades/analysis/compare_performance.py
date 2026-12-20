"""Check the optimized audio path against the pre-optimization engine."""
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from validate import RATES, ROOT, WORK, db, render, signal


def compile_probe(path, baseline, current_curve=False, prototype=False):
    path.mkdir()
    probe = ROOT/'tests/probe.cpp'
    if baseline:
        for name in ('Blades/engine.hpp', 'Blades/drive_table.inc', 'Shelves/aafilter.hpp', 'Shelves/sos.hpp'):
            out = path/'src'/name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(subprocess.check_output(['git', 'show', baseline+':src/'+name], cwd=ROOT))
        if baseline == '9e82e3b':
            include = 'src/Blades/resampling.hpp'
            (path/include).write_bytes(subprocess.check_output(['git','show',baseline+':'+include],cwd=ROOT))
        if prototype:
            from fold_alias import triangle, lead
            header = path/'src/Blades/engine.hpp'
            header.write_text(lead(triangle(header.read_text())))
        if current_curve:
            # Compare algorithms with identical wavefolder calibration.
            curve = 'src/Blades/drive_table.inc'
            (path/curve).write_bytes((ROOT.parent/curve).read_bytes())
        source = path/'probe.cpp'
        source.write_text(probe.read_text().replace('../../src/', 'src/'))
        probe = source
    subprocess.run(['g++', '-march=nehalem', '-std=c++11', '-O3', '-funsafe-math-optimizations',
                    probe, '-o', path/'probe'], check=True)


def compare(original, before, adaptive, calibrated, after, prototype, production, rate):
    t = np.arange(rate)/rate

    def sine(hz):
        return np.sin(2*np.pi*hz*t)

    f = signal(len(t))
    f[:, 0] = 5*(sine(227)+sine(3101))
    f[:, 1] = 600*2**(3*sine(383))
    f[:, 2] = .4+.3*sine(199)
    f[:, 3] = .5+.5*sine(733)
    f[:, 4] = .8+.2*sine(151)
    f[:, 5] = .5+.5*sine(277)
    f[:, 7] = 2000*2**sine(109)
    f[:, 8:12] = .5, .3, .75, .6
    f[:, 12] = .5+.5*sine(541)
    f[:, 13] = sine(3)>0
    f[:, 6] = 5*sine(523)*f[:, 13]
    def check(label, ref, test, volts, rms_db):
        peak = np.max(abs(ref-test))
        relative = db(np.linalg.norm(ref-test)/np.linalg.norm(ref))
        print(f'{rate} Hz {label}   peak difference {peak:.4g} V   relative RMS {relative:.2f} dB')
        if peak > volts or relative > rms_db:
            raise ValueError(f'{label} exceeded {volts} V peak or {rms_db} dB relative RMS')

    check('triangular modulation', render(prototype, f, rate), render(production, f, rate), .001, -90)
    fixed = render(before, f, rate)
    check('fast math', render(original, f, rate), fixed, 1e-7, -130)
    # Keep the all-output optimization comparisons on the original mixer.
    # The new normal and MAIN poles deliberately change phase. Check the
    # unchanged taps of the interval engine against the same voltage limits.
    reference = render(adaptive, f, rate)
    check('modulation', fixed, reference, .03, -72)
    check('interval OUT 1', render(calibrated, f, rate)[0], render(after, f, rate)[0], 1e-7, -130)
    f[:, 13] = 1
    check('interval patched outputs', render(calibrated, f, rate)[:2],
          render(after, f, rate)[:2], 1e-7, -130)

    f = signal(rate)
    f[:, 0] = 5*(sine(440)+.3*sine(3101))
    f[:, 12] = .5
    internal = rate * {44100: 3, 48000: 3, 88200: 2, 96000: 2, 192000: 1}[rate]
    for label, cutoff, resonance, volts, rms_db in [
        ('steady', 379, .488, .001, -90),
        ('cutoff crossing', internal/96*(1+.02*sine(733)), .65, .006, -68),
        ('resonance crossing', 1200, .75+.02*sine(541), .006, -68),
        ('high resonance', 440, .9, 1e-7, -130),
    ]:
        for i in (0, 6):
            f[:, i+1] = cutoff
            f[:, i+2] = resonance
            f[:, i+3:i+6] = .5
        reference = render(adaptive, f, rate)
        check(label, render(before, f, rate), reference, volts, rms_db)
        check('triangular '+label, render(prototype, f, rate), render(production, f, rate), .001, -90)
        check('interval OUT 1 '+label, render(calibrated, f, rate)[0], render(after, f, rate)[0], 1e-7, -130)


if __name__ == '__main__':
    WORK.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        before, after = Path(folder)/'before', Path(folder)/'after'
        original = Path(folder)/'original'
        compile_probe(original, 'b96abad')
        compile_probe(before, 'b5927de')
        adaptive = Path(folder)/'adaptive'
        compile_probe(adaptive, '681bf0d')
        calibrated = Path(folder)/'calibrated'
        compile_probe(calibrated, '681bf0d', current_curve=True)
        compile_probe(after, '9e82e3b')
        prototype, production = Path(folder)/'prototype', Path(folder)/'production'
        compile_probe(prototype, '9e82e3b', prototype=True)
        compile_probe(production, None)
        for rate in RATES:
            compare(original, before, adaptive, calibrated, after, prototype, production, rate)
