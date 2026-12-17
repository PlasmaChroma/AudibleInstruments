"""Check the optimized audio path against the pre-optimization engine."""
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from validate import RATES, ROOT, WORK, db, render, signal


def compile_probe(path, baseline):
    path.mkdir()
    probe = ROOT/'tests/probe.cpp'
    if baseline:
        for name in ('Blades/engine.hpp', 'Blades/drive_table.inc', 'Shelves/aafilter.hpp', 'Shelves/sos.hpp'):
            out = path/'src'/name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(subprocess.check_output(['git', 'show', 'b96abad:src/'+name], cwd=ROOT))
        source = path/'probe.cpp'
        source.write_text(probe.read_text().replace('../../src/', 'src/'))
        probe = source
    subprocess.run(['g++', '-march=nehalem', '-std=c++11', '-O3', '-funsafe-math-optimizations',
                    probe, '-o', path/'probe'], check=True)


def compare(before, after, rate):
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
    a = render(before, f, rate)
    b = render(after, f, rate)
    peak = np.max(abs(a-b))
    relative = db(np.linalg.norm(a-b)/np.linalg.norm(a))
    print(f'{rate} Hz   peak difference {peak:.4g} V   relative RMS {relative:.2f} dB')
    if peak > 1e-7:
        raise ValueError('Audio difference exceeded 0.1 microvolt')


if __name__ == '__main__':
    WORK.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        before, after = Path(folder)/'before', Path(folder)/'after'
        compile_probe(before, True)
        compile_probe(after, False)
        for rate in RATES:
            compare(before, after, rate)
