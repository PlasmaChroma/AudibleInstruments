"""Measure jack loading and back-action with TI output stages on fixed rails."""
import csv
import tempfile
from pathlib import Path

import numpy as np

from board import WORK, configure, prepare, run
from pcb_audit import read_board
from validate import db

OUTPUTS = [('a',191,12,'IC18.1'), ('b',193,14,'IC21.14'), ('main',192,13,'IC8.14')]


def sweep(path, base, ohms, pf):
    deck = base
    for node, part, jack, _ in OUTPUTS:
        deck += f'R{part} {node} j{jack} 1k\n'
        if ohms:
            deck += f'Rload{jack} j{jack} 0 {ohms}\n'
        if pf:
            deck += f'Cload{jack} j{jack} 0 {pf}p\n'
    data = run(path, deck, 'ac dec 40 20 20000\nwrdata measure.dat v(a) v(b) v(main) v(j12) v(j14) v(j13) v(normal)')
    assert len(data[0]) == 121
    return data[0], data[1::2]+1j*data[2::2]


def compare(path, writer):
    values, pins, nets = read_board()
    for _, part, jack, pin in OUTPUTS:
        assert values[f'R{part}'] == '1.0k' and pins[pin] == pins[f'R{part}.1']
        assert set(nets[pins[f'R{part}.2']]) == {f'J{jack}.P3',f'R{part}.2'}
    prepare(path, True)
    base = configure(path,True,0) + """
Vin lp 0 dc 0 ac 1
Xm1 0 0 lp pos neg 0 a morph knob=0
Xm2 0 0 lp pos neg 0 b morph knob=0
Xroute 0 a b pos neg 0 normal main routing knob=.75
Rinput normal 0 30k
"""
    freq, ref = sweep(path, base, 0, 0)
    np.testing.assert_allclose(ref[:3],ref[3:6])
    for ohms, pf in [(100000,0),(30000,0),(10000,0),(100000,200),(10000,1000)]:
        _, y = sweep(path,base,ohms,pf)
        ratio = y/ref
        divider = 1/(1+1000/ohms+2j*np.pi*freq*1000*pf*1e-12)
        np.testing.assert_allclose(y[3:6]/y[:3], np.tile(divider,(3,1)),rtol=1e-6)
        for i, (node, _, jack, _) in enumerate(OUTPUTS):
            gain = db(ratio[3+i])
            writer.writerow([jack,ohms,pf,gain[0],gain[-1],np.angle(ratio[3+i,-1],deg=True),
                             max(abs(db(ratio[i]))),max(abs(db(ratio[-1])))])


if __name__ == '__main__':
    WORK.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as tmp, (WORK/'jack-loads.csv').open('w') as f:
        writer = csv.writer(f,lineterminator='\n')
        writer.writerow('jack,ohms,pF,gain20_dB,gain20k_dB,phase20k_deg,max_internal_delta_dB,max_normal_delta_dB'.split(','))
        compare(Path(tmp),writer)
