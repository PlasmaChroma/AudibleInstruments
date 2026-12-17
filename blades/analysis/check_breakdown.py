"""Check the two PSpice reverse currents independently, without vendor files."""
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from drive import ROOT, SPICE, WORK

DECK = """Reverse breakdown, two isolated branches and combined series path
.include spice/models/breakdown.lib
.temp {temperature}
.options reltol=1e-9 abstol=1e-15 vntol=1e-11
Vtest k 0 0
VsenseH k h 0
VsenseL k l 0
Xh 0 h reverse_knee knee=5.1 tempco=-1.72m hi=100n nhi=1.2
Xl 0 l reverse_knee knee=5.1 tempco=-1.72m lo=50m
Xboth a k reverse_knee knee=5.1 tempco=-1.72m hi=100n nhi=1.2 lo=50m
Rseries a 0 2.05
.control
set wr_singlescale
set numdgt=15
dc Vtest 4.55 5.1 0.005
wrdata check.dat i(VsenseH) i(VsenseL) v(a)
quit
.endc
.end
"""


def check(path, temperature):
    (path / 'check.cir').write_text(DECK.format(temperature=temperature))
    result = subprocess.run([SPICE, '-n', '-b', 'check.cir'], cwd=path,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, timeout=30)
    if result.returncode or 'aborted' in result.stdout.lower() or 'Error' in result.stdout:
        raise RuntimeError(result.stdout)
    voltage, high, low, drop = np.loadtxt(path / 'check.dat').T
    np.testing.assert_allclose(voltage, np.linspace(4.55, 5.1, 111), atol=1e-10, rtol=0)
    # PSpice Reference Manual pp. 134-135. Evaluate at the intrinsic junction.
    vt = 1.380649e-23 * (temperature + 273.15) / 1.602176634e-19
    knee = 5.1 * (1 - .00172 * (temperature - 27))
    for current, scale, n in [(high, 1e-7, 1.2), (low, .05, 1)]:
        expected = scale * np.exp((voltage - knee) / (n * vt))
        np.testing.assert_allclose(current, expected, rtol=1e-7, atol=1e-15)
    x = (voltage - drop - knee) / vt
    expected = 1e-7 * np.exp(x / 1.2) + .05 * np.exp(x)
    np.testing.assert_allclose(drop / 2.05, expected, rtol=1e-7, atol=1e-14)
    print(f'{temperature} C, BV = {knee:.5f} V, both terms and shared resistance passed')


if __name__ == '__main__':
    WORK.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as directory:
        path = Path(directory)
        (path / 'spice').symlink_to(ROOT / 'spice')
        for temp in (17, 27, 37, 47):
            check(path, temp)
