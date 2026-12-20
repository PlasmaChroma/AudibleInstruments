"""Compare two built Rack plugins with the same polyphony tests and timing harness."""
import argparse
import csv
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from rack_audit import SDK, ROOT, WORK


def compare(before, after, folder, cpu):
    env = dict(os.environ, LD_LIBRARY_PATH=str(SDK))
    traces = []
    bench = []
    for i, plugin in enumerate((before, after)):
        def build(test):
            exe = folder / (test + str(i))
            subprocess.run(['g++', '-O3', '-std=c++11', '-I'+str(SDK/'include'),
                            '-I'+str(SDK/'dep/include'), ROOT/'tests'/(test+'.cpp'),
                            plugin.resolve(), '-L'+str(SDK), '-lRack', '-o', exe], check=True)
            return exe

        raw = subprocess.check_output([build('polyphony'), '--trace'], env=env)
        traces.append(np.frombuffer(raw, dtype=np.float32).astype(float))
        bench.append(build('benchmark'))

    old, new = traces
    assert old.size and old.shape == new.shape
    peak = abs(new - old).max()
    rms = np.linalg.norm(new - old)/np.linalg.norm(old)
    print(old.size, 'samples, peak difference V', peak, 'relative RMS', rms, flush=True)
    if not (peak < .0001 and rms < 1e-6):
        raise ValueError('Check polyphonic audio differences')

    if cpu is None:
        return
    with (WORK/'cpu-polyphony.csv').open('w') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow('run,build,module,rate,patch,voices,median_pct,min_pct,max_pct'.split(','))
        for run, i in enumerate((0, 1, 1, 0), 1):
            raw = subprocess.check_output(['taskset', '-c', str(cpu), bench[i], '--poly'],
                                          env=env, text=True)
            rows = list(csv.reader(raw.splitlines()))[1:]
            assert len(rows) == 78
            for row in rows:
                writer.writerow([run, ('before', 'after')[i], *row])
            f.flush()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path, help='saved plugin built from 25d4ccd')
    parser.add_argument('after', type=Path, nargs='?', default=ROOT.parent/'plugin.so')
    parser.add_argument('--cpu', type=int, help='also benchmark on this Linux CPU')
    args = parser.parse_args()
    WORK.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        compare(args.before, args.after, Path(folder), args.cpu)
