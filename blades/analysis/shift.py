"""DC tracking and modulation response of the Blades cutoff link."""
import argparse
import csv
from pathlib import Path
import tempfile

import numpy as np

from validate import ROOT, WORK, spice


def sweep(path, link, source, amount):
    trim = 2500*(.3/(.66*np.log10(2))-1)
    inputs = ['0']*4
    inputs[source] = 'in'
    a, b, c, d = inputs
    deck = f""".include spice/subcircuits/shift.lib
Vn neg 0 -5
Vin in 0 dc 0 ac 1
Xone neg {a} {b} 0 pre1 fc1 tuning trim={trim} amount={amount}
Xtwo neg {c} {d} pre1 pre2 fc2 tuning trim={trim} amount={amount} link={link} second=1
"""
    _, x, y = spice(path, deck, 'dc Vin -1 1 1\nwrdata measure.dat v(fc1) v(fc2)')
    semis = -12/(.66*np.log10(2))
    offset = semis*(y[1]-x[1])
    slope = semis*np.array([x[2]-x[0], y[2]-y[0]])/2
    _, re, im = spice(path, deck, 'ac lin 3 5000 15000\nwrdata measure.dat v(fc2)')
    phase = np.angle((re[1]+1j*im[1])*semis/slope[1], deg=True) if abs(slope[1])>.01 else ''
    return [offset, *slope, phase]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    WORK.mkdir(exist_ok=True)
    rows = []
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        path = Path(tmp)
        (path/'spice').symlink_to(ROOT/'spice')
        for link in (0, 1):
            for source, name in enumerate(('voct1','fm1','voct2','fm2')):
                for amount in ((-1, -.5, 0, .5, 1) if source%2 else (0,)):
                    result = sweep(path, link, source, amount)
                    expected = 12*amount/(1+.025*(1-amount**2)) if source%2 else 12
                    np.testing.assert_allclose(result[1:3], [expected if source<2 else 0,
                        expected if source>=2 or link else 0], atol=.01)
                    rows.append([link, name, amount, *result])
    target = ROOT/'reference' if args.write else WORK
    with (target/'shift.csv').open('w', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow('shift,input,amount,noon_offset_st,first_st_per_V,second_st_per_V,second_phase_10k_deg'.split(','))
        for row in rows:
            writer.writerow([f'{x:.8g}' if isinstance(x, float) else x for x in row])


if __name__ == '__main__':
    main()
