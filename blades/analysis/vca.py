"""Test a V2164 sensitivity model independently and in the Blades drive path."""
from pathlib import Path
import re
import shutil
import tempfile

import numpy as np

from board import ROOT, WORK, model_library, onset, run, save


def spectrum(path, circuit, node, step):
    t, y = run(path, circuit, f'tran 1u 3m 0 {step}u\nlinearize v({node})\nwrdata measure.dat v({node})')
    np.testing.assert_allclose(t[-1], .003, atol=1e-9)
    bins = abs(np.fft.rfft(y[-1001:-1]))
    return np.sqrt(2)*bins[1]/1000, 100*np.linalg.norm(bins[2:21])/bins[1]


def slew(path, deck):
    circuit = deck + """Vctrl ctrl 0 0
Iin 0 input pulse(-1m 1m 1u 1n 1n 5u 10u)
Xcell input out ctrl vca_trial
Rout out 0 1
"""
    t, y = run(path, circuit, 'tran 2n 4u 0 2n\nwrdata measure.dat v(out)')
    peak = max(np.diff(y)/np.diff(t))*.001
    np.testing.assert_allclose(peak, .7, rtol=.001)
    print('Slew (mA/us)', peak)


def filter_trial(path, deck):
    circuit, count = re.subn(r'^(XIC16[ABD] .*) v2164$', r'\1 vca_trial', deck, flags=re.M)
    if count != 3:
        raise ValueError('Check IC16')
    for hz in (100, 440, 1000, 4000, 10000, 18000):
        yield [hz, *onset(path, circuit, hz, (.035, .2))]


def measure(path, deck):
    for voltage in (-.66, 0, .66):
        circuit = deck + f"""Vctrl ctrl 0 {voltage}
Iin 0 input dc 0 ac 1
Xcell input out ctrl vca_trial
Rout out 0 1
"""
        f, a, b = run(path, circuit, 'ac dec 200 10 10Meg\nwrdata measure.dat v(out)')
        g = abs(a+1j*b)
        np.testing.assert_allclose(g[0], 10**(-voltage/.66), rtol=1e-5)
        pole = np.interp(g[0]/np.sqrt(2), g[::-1], f[::-1])
        np.testing.assert_allclose(pole, 200000 if voltage else 500000, rtol=.001)
        print('control, pole', voltage, pole)
    for level in (0, 22):
        peak = .775 * np.sqrt(2) * 10**(level/20)
        circuit = deck + f"""Vctrl ctrl 0 0
Iin 0 input sin(0 {peak/30000} 1k)
Xcell input out ctrl vca_trial
Vground out 0 0
Htest test 0 Vground 30k
"""
        rms, thd = spectrum(path, circuit, 'test', .1)
        np.testing.assert_allclose(thd, 1 if level else .16, rtol=.03)
        print('dBu, rms, THD percent', level, rms, thd)
    for gain in (.43, 1):
        for peak in (.1, 1, 5):
            for profile in ('nominal', 'trial'):
                circuit = deck + f"""Vin input 0 sin(0 {peak} 1k)
Xd input 0 pos neg drive drive1 drive={gain} fold=1 jack=0
"""
                if profile == 'trial':
                    circuit = circuit.replace('XIC4D input tia gaincv v2164 mincv=-0.9',
                                              'XIC4D input tia gaincv vca_trial')
                    if 'XIC4D input tia gaincv vca_trial' not in circuit:
                        raise ValueError('Check IC4D')
                fine = spectrum(path, circuit, 'drive', .05)
                np.testing.assert_allclose(fine, spectrum(path, circuit, 'drive', .1), rtol=.005)
                yield [profile, gain, peak, *fine]


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        path = Path(tmp)
        shutil.copytree(ROOT/'spice', path/'spice')
        deck = model_library() + '\n.include spice/models/vca-trial.lib\n'
        slew(path, deck)
        save('vca-filter', 'nominal_Hz,crossing_Hz,onset_V', list(filter_trial(path, deck)))
        save('vca', 'profile,drive,input_peak_V,fundamental_rms_V,THD2_20_percent',
             list(measure(path, deck)))
