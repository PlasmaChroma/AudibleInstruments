"""Generate or verify the Blades sheet 1 reference. Run from any directory."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / '.work'
BENCH = (ROOT / 'spice/testbenches/drive.cir').read_text()
LOCAL = WORK / 'ng/usr/bin/ngspice'
SPICE = LOCAL if LOCAL.exists() else shutil.which('ngspice')
# R17 fraction, R80 electrical fraction, J3 voltage (None = unpatched)
CASES = {
    'minimum': (0, 0, None),
    'near_unity': (.43, 0, None),
    'clip': (1, 0, None),
    'blend': (1, .1, None),
    'fold': (1, 1, None),
    'patched_zero': (0, 0, 0),
    'patched_2v': (0, 0, 2),
}


def simulate(drive, fold, cv, *, rctrl=5000, step=0.05):
    deck = BENCH.replace('drive=1 fold=1 jack=0',
                         f'drive={drive} fold={fold} jack={int(cv is not None)}')
    deck = deck.replace('Vcv cv 0 0', f'Vcv cv 0 {cv or 0}')
    deck = deck.replace('0.05u', f'{step}u')
    deck = deck.replace('.temp 27', f'.temp 27\n.param rctrl={rctrl}')
    with tempfile.TemporaryDirectory(dir=WORK) as directory:
        path = Path(directory)
        (path / 'spice').symlink_to(ROOT / 'spice')
        (path / 'drive.cir').write_text(deck)
        result = subprocess.run([SPICE, '-n', '-b', 'drive.cir'], cwd=path,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, timeout=60)
        if result.returncode or 'aborted' in result.stdout.lower() or 'Error' in result.stdout:
            raise RuntimeError(result.stdout)
        dc, wave = [np.loadtxt(path / name, skiprows=1)
                    for name in ('transfer.dat', 'waveform.dat')]
    np.testing.assert_allclose(dc[:, 0], np.linspace(-5, 5, 2001), atol=1e-10)
    np.testing.assert_allclose(wave[:, 0], np.arange(2001)*2e-6, atol=1e-12)
    for data in (dc, wave):
        if not np.isfinite(data).all() or np.max(abs(data[:, -1])) >= 11:
            raise ValueError('Nonfinite result or mixer at rail')
    np.testing.assert_allclose(dc[:, -1], -dc[::-1, -1], atol=2e-4)
    return dc, wave[:, 1]


def validate(results):
    dc = {name: pair[0] for name, pair in results.items()}
    np.testing.assert_allclose(dc['minimum'][:, 1], 5*100/220, atol=.002)
    np.testing.assert_allclose(dc['patched_2v'][:, 1], 2, atol=.001)
    if np.max(abs(dc['patched_zero'][:, -1])) > .001:
        raise ValueError('Patched zero should mute minimum drive')
    gain = dc['near_unity'][1001, -1] / .005
    np.testing.assert_allclose(gain, 1, atol=.05)
    if np.min(np.diff(dc['clip'][:, -1])) < -1e-5:
        raise ValueError('Soft clip should be monotone')
    slopes = np.diff(dc['fold'][1000:, -1])
    if np.count_nonzero(np.diff(np.sign(slopes))) != 2:
        raise ValueError('Expected two turns on the positive half curve')
    # Check the CV divider and exponential law independently of the diodes.
    for name in ('minimum', 'near_unity', 'clip'):
        row = dc[name][1001]
        np.testing.assert_allclose(-row[3]/row[0], 10**(-row[2]/.66), rtol=.002)
    fine = simulate(*CASES['fold'], step=.025)[1]
    delta = np.max(abs(fine - results['fold'][1]))
    if delta > .001:
        raise ValueError(f'Timestep error {delta} V')
    print(f'Gain at 43% = {gain:.4f}, max timestep difference = {delta:.6f} V')
    for r in (4500, 5000, 5500):
        row = simulate(*CASES['clip'], rctrl=r)[0][1001]
        print(f'{r} ohm control input, VCA gain = {-row[3]/row[0]:.3f}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='replace stored reference')
    args = parser.parse_args()
    if not SPICE:
        parser.error('Install ngspice or extract it under blades/.work/ng')
    WORK.mkdir(exist_ok=True)
    results = {key: simulate(*case) for key, case in CASES.items()}
    validate(results)
    files = {}
    for name, (dc, wave) in results.items():
        files[name] = ('audio_V,j3_V,gaincv_V,clip_V,stage1_V,stage2_V,out_V', dc)
    files['sine'] = ('time_s,' + ','.join(k+'_V' for k in CASES),
                     np.column_stack([np.arange(2001)*2e-6, *(w for d, w in results.values())]))
    for name, (header, data) in files.items():
        target = ROOT / 'reference' / (name + '.csv')
        if args.write:
            np.savetxt(target, data, delimiter=',', header=header, comments='', fmt='%.9g')
        else:
            with target.open() as source:
                if source.readline().strip() != header:
                    raise ValueError(f'Column mismatch in {target}')
                np.testing.assert_allclose(data, np.loadtxt(source, delimiter=','),
                                           atol=1e-4, rtol=1e-5, err_msg=name)
    print('Reference written' if args.write else 'Reference checks passed')


if __name__ == '__main__':
    main()
