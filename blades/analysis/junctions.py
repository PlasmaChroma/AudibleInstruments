"""Measure the quadrature current of the isolated D21/D24 pair."""
import argparse
import csv
from pathlib import Path
import tempfile

import numpy as np

from validate import ROOT, WORK, model_library, spice


def pair(path, amp, hz, n):
    deck = model_library()+f"""
Vtest in 0 sin(0 {amp} {hz})
XD1 in mid BZT585B5V1T
XD2 0 mid BZT585B5V1T
"""
    dt = 1/(hz*n)
    t, current = spice(path, deck, f'tran {dt} {40/hz} 0 {dt/4}\n'
                       'linearize i(Vtest)\nwrdata measure.dat i(Vtest)')
    np.testing.assert_allclose(t[-1], 40/hz)
    # Real FFT coefficients are in quadrature with the sine voltage.
    # Divide each current harmonic by its own angular frequency.
    y = -current[-n-1:-1]
    bins = np.fft.rfft(y)*2/n/(2*np.pi*hz*amp*1e-12)
    return bins[[1, 3]].real/[1, 3]


def predicted(amp, plateau):
    b = amp*np.sin(2*np.pi*np.arange(4096)/4096)
    if plateau:
        v = np.maximum(0, abs(b)-.55)/.9
        q = b*(.66+.34/(1+v*v))
    else:
        q = b/(1+.14*abs(b))
    return -np.fft.rfft(q)[[1,3]].imag*200/(len(b)*amp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    WORK.mkdir(exist_ok=True)
    target = ROOT/'reference' if args.write else WORK
    rows = []
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        path = Path(tmp)
        (path/'spice').symlink_to(ROOT/'spice')
        for hz in (1000, 10000):
            for amp in (.05, .1, .2, .4, .6, .8, 1., 1.5, 2., 3., 4.):
                coarse, fine = [pair(path, amp, hz, n) for n in (256, 512)]
                np.testing.assert_allclose(coarse, fine, atol=.02)
                rows.append([hz, amp, *fine, *predicted(amp, False), *predicted(amp, True)])
    with (target/'junctions.csv').open('w', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow('Hz,peak_V,ref_1_pF,ref_3_pF,dsp_1_pF,dsp_3_pF,trial_1_pF,trial_3_pF'.split(','))
        for row in rows:
            writer.writerow([f'{x:.8g}' for x in row])
    data = np.array(rows)
    for i in (4, 6):
        print('RMS errors in pF', np.sqrt(np.mean((data[:, i:i+2]-data[:, 2:4])**2, axis=0)))


if __name__ == '__main__':
    main()
