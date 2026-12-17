"""Check Blades sheet 3 with ideal sources on the VCA control pins."""
import argparse
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from drive import ROOT, WORK, SPICE, vendor_model

BENCH = (ROOT / 'spice/testbenches/filter.cir').read_text()
CORE = (ROOT / 'spice/subcircuits/filter.lib').read_text()
DEVICES = (ROOT / 'spice/models/analog.lib').read_text()
RC = 30e3 * 220e-12


def voltage(gain):
    return -.66 * np.log10(gain)


def run(path, model, hz, gain, analysis, *, source=None):
    deck = BENCH.split('ac dec')[0]
    if source is not None:
        deck = '\n'.join('Vin input 0 ' + source if line.startswith('Vin ') else line
                         for line in deck.splitlines()) + '\n'
    deck = deck.replace('0.912', str(voltage(2 * np.pi * RC * hz)))
    deck = deck.replace('Vr res 0 0.8', f'Vr res 0 {voltage(gain)}')
    deck = deck.replace('spice/subcircuits/filter.lib', 'core.lib')
    core = CORE
    flags = ['-n']
    if model == 'no-Cjo':
        # Remove only the nominal Zener junction capacitance.
        devices = DEVICES.replace('cjo=80p', 'cjo=0')
        (path / 'devices.lib').write_text(devices)
        deck = deck.replace('spice/models/analog.lib', 'devices.lib')
    elif model == 'corrected':
        flags = []
        (path / '.spiceinit').write_text('set ngbehavior=ps\n')
        core = core.replace('D21 bandin pair z5v1', 'XD21 bandin pair BZT585B5V1T')
        core = core.replace('D24 bp pair z5v1', 'XD24 bp pair BZT585B5V1T')
        core = vendor_model(True).decode() + '\n' + core
    (path / 'core.lib').write_text(core)
    (path / 'bench.cir').write_text(deck + analysis + '\nquit\n.endc\n.end\n')
    data = path / 'response.dat'
    data.unlink(missing_ok=True)
    r = subprocess.run([SPICE, *flags, '-b', 'bench.cir'], cwd=path, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
    if r.returncode or not data.exists() or any(token in r.stdout.lower()
            for token in ('error', 'aborted', 'unrecognized parameter')):
        raise RuntimeError(r.stdout)
    values = np.loadtxt(data)
    if not np.isfinite(values).all():
        raise ValueError('Nonfinite ngspice result')
    return values.T


def response(path, model, hz, gain, steps):
    analysis = (f'ac lin {steps} {hz*.65} {hz*1.1}\n'
                'wrdata response.dat v(hp) v(bp) v(lp)')
    freq, hr, hi, br, bi, lr, li = run(path, model, hz, gain, analysis)
    hp, bp, lp = hr + 1j*hi, br + 1j*bi, lr + 1j*li
    # 1/Hbp = damping + j (f/f0 - f0/f) for the ideal model.
    inv = 1 / bp
    if len(freq) != steps or not inv.imag[0] < 0 < inv.imag[-1] or np.any(np.diff(inv.imag) <= 0):
        raise ValueError('Missing or ambiguous bandpass phase crossing')
    f0 = np.interp(0., inv.imag, freq)
    damping = np.interp(f0, freq, inv.real)
    # The equal zero-bias junction capacitances form a series pair
    # between BP and the input of the frequency VCA, upstream of its gain.
    c_pair = {'no-Cjo': 0., 'nominal': 40e-12, 'corrected': 100e-12}[model]
    predicted = hz / np.sqrt(1 + 2 * np.pi * hz * 30e3 * c_pair)
    np.testing.assert_allclose(f0 / predicted, 1., atol=.002)
    if model == 'no-Cjo':
        # Check summing polarity and LP integration away from the singular peak.
        np.testing.assert_allclose((hp + 1 + lp) / bp, -.1, atol=.006)
        np.testing.assert_allclose(lp / bp, 1j * hz / freq, atol=.003)
        np.testing.assert_allclose(f0 / hz, 1., atol=.005)
    return f0, damping


def sweep(path, model, hz, steps):
    gains = [.04, .06, .15, .5]
    measurements = [response(path, model, hz, gain, steps) for gain in gains]
    damping = np.array([d for f, d in measurements])
    if not damping[0] < 0 < damping[1] or np.any(np.diff(damping) <= 0):
        raise ValueError('Unexpected resonance feedback sign or onset')
    threshold = np.interp(0., damping[:2], gains[:2])
    return measurements[2][0], threshold


def ring(path, model, gain, samples):
    # 1 kHz, small excitation. Fit RMS over 5-cycle blocks before limiting.
    dt = .001 / samples
    analysis = (f'tran {dt} 40m 0 {dt}\nlinearize v(bp)\n'
                'wrdata response.dat v(bp)')
    time, band = run(path, model, 1000., gain, analysis)
    np.testing.assert_allclose(time[-1], .04, atol=dt)
    blocks = band[:40*samples].reshape(8, -1)
    rms = np.sqrt(np.mean(blocks**2, axis=1))
    return np.log(rms[-1] / rms[1]) / .03


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--corrected-zener', action='store_true',
                        help='also run the local vendor model with the breakdown adapter')
    args = parser.parse_args()
    if not SPICE:
        parser.error('Install ngspice or extract it under blades/.work/ng')
    WORK.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        path = Path(folder)
        (path / 'spice').symlink_to(ROOT / 'spice')
        models = ['no-Cjo', 'nominal']
        if args.corrected_zener:
            models.append('corrected')
        print('D21/D24     ideal Hz    BP zero-phase Hz (G=.15)    onset G     onset V')
        for model in models:
            for hz in (100, 1000, 10000, 18000):
                coarse = sweep(path, model, hz, 301)
                freq, onset = sweep(path, model, hz, 601)
                np.testing.assert_allclose(coarse, (freq, onset), rtol=1e-5)
                print(f'{model:10} {hz:9} {freq:23.3f} {onset:15.6f} {voltage(onset):11.6f}', flush=True)
                if hz == 1000:
                    for sign in (-1, 1):
                        gain = onset + sign * .005
                        rate = ring(path, model, gain, 128)
                        fine = ring(path, model, gain, 256)
                        if not np.isfinite(fine) or sign * fine >= 0:
                            raise ValueError('Transient disagrees with predicted onset')
                        np.testing.assert_allclose(rate, fine, rtol=.01)
                        print(f'  G={gain:.6f}, envelope slope {fine:+.3f} /s')


if __name__ == '__main__':
    main()
