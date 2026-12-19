"""Check the folder diode fit and sensitivity of the Blades fold positions."""
from pathlib import Path
import shutil
import tempfile

import numpy as np

from board import ROOT, WORK, model_library, run, save


def junction(path):
    # Approximate readings from the middle curve of onsemi 1N914BWT/D Fig. 1.
    current = np.array([10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000])*1e-6
    target = np.array([390, 416, 467, 496, 521, 571, 605, 633, 690, 725])*1e-3
    circuit = """.include spice/models/1n4148wt.lib
.temp 25
Itest 0 src 0
Vsense src node 0
Dfit node 0 fold4148
Dold old 0 d4148
Bcopy 0 old I={i(Vsense)}
"""
    amps, fit, old = run(path, circuit, 'dc Itest 10u 10m 10u\nwrdata measure.dat v(node) v(old)')
    fitted = np.interp(current, amps, fit)
    baseline = np.interp(current, amps, old)
    np.testing.assert_allclose(fitted, target, atol=.009)
    print('Maximum forward error (mV), generic and fit',
          max(abs(baseline-target))*1000, max(abs(fitted-target))*1000)
    return zip(current, target, baseline, fitted)


def capacitance(path):
    # Small-signal susceptance includes diffusion capacitance near zero bias.
    for bias, pf in ((0, .567), (5, .524), (10, .481), (15, .463)):
        circuit = f""".include spice/models/1n4148wt.lib
.temp 25
Vtest node 0 dc {-bias} ac 1
Dfit node 0 fold4148
"""
        f, _, imag = run(path, circuit, 'ac lin 3 900k 1100k\nwrdata measure.dat i(Vtest)')
        np.testing.assert_allclose(-imag*1e12/(2*np.pi*f), pf, atol=.035)


def turns(path):
    circuit = model_library() + """Vin raw 0 0
Xd raw 0 pos neg drive drive1 drive=1 fold=1 jack=0
"""
    # Change one feedback ratio at a time. These are deterministic corners.
    for name in ('nominal', 'R58', 'R51', 'R61', 'R50'):
        for scale in ((1.,) if name == 'nominal' else (.99, 1.01)):
            lines = circuit.splitlines()
            if name != 'nominal':
                i, = [n for n, line in enumerate(lines) if line.startswith(name+' ')]
                prefix, value = lines[i].rsplit(' ', 1)
                lines[i] = f'{prefix} {float(value[:-1])*scale}k'
            x, y = run(path, '\n'.join(lines), 'dc Vin 0 .45 .000025\nwrdata measure.dat v(drive)')
            indices = np.flatnonzero(np.diff(np.sign(np.diff(y))))+1
            if len(indices) != 2:
                raise ValueError('Expected two positive turns')
            yield [name, scale, *x[indices], *y[indices]]


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        path = Path(tmp)
        shutil.copytree(ROOT/'spice', path/'spice')
        capacitance(path)
        save('folder-diode', 'current_A,typical_V,generic_V,fit_V', junction(path))
        save('folder-corners', 'part,scale,turn1_V,turn2_V,out1_V,out2_V', list(turns(path)))
