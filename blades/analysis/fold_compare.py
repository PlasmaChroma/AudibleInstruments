"""Compare the shipping drive against the interval and triangular prototypes."""
import csv
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from fold_alias import WORK, build, measure


def main(path):
    variants = ('stock', 'lead', 'production')
    for name in variants:
        build(path, name)
    with (WORK/'fold-compare.csv').open('w') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['rate', 'quality', 'peak_V', 'tone_Hz', 'stock_dB', 'lead_dB', 'production_dB'])
        for rate in (48000, 96000):
            for mode, quality in enumerate(('high', 'balanced', 'economy')):
                changes = []
                for hz in (970, 3070, 5090, 7970):
                    for peak in (.5, 1, 2, 5):
                        ratios = [next(measure(path/name, rate, mode, peak, hz))[0] for name in variants]
                        w.writerow([rate, quality, peak, hz, *ratios])
                        # Routing zero isolates the drive from the normal feed.
                        assert abs(ratios[1]-ratios[2]) < .01
                        changes.append(ratios[0]-ratios[2])
                print(rate, quality, 'improved', sum(x > 0 for x in changes),
                      'median dB', np.median(changes), flush=True)
                if mode == 0:
                    assert min(changes) > 8
    for name in variants:
        build(path, name, timing=True)
    cpu = min(os.sched_getaffinity(0))
    with (WORK/'fold-cost.csv').open('w') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['rate', 'quality', 'cutoff', 'peak_V', 'fold', 'round', *variants])
        for rate in (48000, 96000):
            for mode, quality in enumerate(('high', 'balanced', 'economy')):
                for cutoff, peak, fold in [(18000, 1, 1), (18000, 5, 1), (379, 1, .5)]:
                    for i in range(6):
                        times = {}
                        order = variants[i//2:] + variants[:i//2]
                        for name in (order if i%2 == 0 else order[::-1]):
                            args = (rate, mode, peak, 3070, fold, 0, 11, cutoff)
                            raw = subprocess.check_output(['taskset', '-c', str(cpu), path/name,
                                                           *map(str, args)])
                            times[name] = np.median(np.fromstring(raw, sep=' '))
                        w.writerow([rate, quality, cutoff, peak, fold, i, *[times[n] for n in variants]])


if __name__ == '__main__':
    WORK.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        main(Path(folder))
