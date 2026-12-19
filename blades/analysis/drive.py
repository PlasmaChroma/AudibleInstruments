"""Generate or verify the Blades sheet 1 reference. Run from any directory."""
import argparse
from functools import partial
import hashlib
import re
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


ZENER = WORK / 'vendor/BZT585B5V1TQ.spice.txt'
ZENER_SHA256 = '22cf933473663eb5cc1d9dafeb12ec4c8cca5c58af98de763f2934c146759340'


def correct_breakdown(model):
    """Adapt only DR2 from the hash-checked model, in memory."""
    text = model.decode('ascii')
    card = next(line for line in text.splitlines() if line.startswith('.model DR2 '))
    params = dict(field.split('=') for field in card.split('(', 1)[1].rstrip(')').split())
    # Share RS between both reverse currents and the original forward path.
    # Remove native BV so ngspice cannot count the high-current term twice.
    branch = f"""Rdr2 1 intrinsic {params['RS']}
D3 intrinsic 2 DR2
Xknee intrinsic 2 reverse_knee knee={params['BV']} tempco={params['TBV1']}
+ hi={params['IBV']} nhi={params['NBV']} lo={params['IBVL']} nlo={params.get('NBVL', '1')}"""
    text = text.replace('D3 1 2 DR2', branch).replace(card, f".model DR2 D(N={params['N']})")
    return ('.include spice/models/breakdown.lib\n' + text).encode()


def vendor_model(corrected=False):
    model = ZENER.read_bytes()
    if hashlib.sha256(model).hexdigest() != ZENER_SHA256:
        raise ValueError(f'Unexpected vendor model revision at {ZENER}')
    return correct_breakdown(model) if corrected else model


def vendor_deck(corrected=False):
    """Substitute only the limiter pair, leaving the folding diodes unchanged."""
    model = vendor_model(corrected)
    drive = (ROOT / 'spice/subcircuits/drive.lib').read_text()
    for part, node in [('D4', 'clip'), ('D5', 'tia')]:
        original = f'{part} {node} common z5v1'
        if drive.count(original) != 1:
            raise ValueError(f'Check {part} wiring before substituting vendor model')
        drive = drive.replace(original, f'X{part} {node} common BZT585B5V1T')
    if corrected:
        model += b'\n' + (ROOT/'spice/models/1n4148wt.lib').read_bytes()
        if drive.count(' d4148') != 4:
            raise ValueError('Check folder topology')
        drive = drive.replace(' d4148', ' fold4148')
    return model + b'\n' + drive.encode()


def simulate(drive, fold, cv, *, rctrl=5000, step=0.05, vendor=None, temperature=27):
    deck = BENCH.replace('drive=1 fold=1 jack=0',
                         f'drive={drive} fold={fold} jack={int(cv is not None)}')
    deck = deck.replace('Vcv cv 0 0', f'Vcv cv 0 {cv or 0}')
    deck = deck.replace('0.05u', f'{step}u')
    deck = deck.replace('.temp 27', f'.temp {temperature}\n.param rctrl={rctrl}')
    with tempfile.TemporaryDirectory(dir=WORK) as directory:
        path = Path(directory)
        (path / 'spice').symlink_to(ROOT / 'spice')
        flags = ['-n']
        if vendor is not None:
            # PSpice mode handles T_ABS. Use a private init file in the run directory.
            (path / '.spiceinit').write_text('set ngbehavior=ps\n')
            flags = []
            (path / 'vendor.lib').write_bytes(vendor)
            deck = deck.replace('spice/subcircuits/drive.lib', 'vendor.lib')
        (path / 'drive.cir').write_text(deck)
        result = subprocess.run([SPICE, *flags, '-b', 'drive.cir'], cwd=path,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, timeout=60)
        if result.returncode or 'aborted' in result.stdout.lower() or 'Error' in result.stdout:
            raise RuntimeError(result.stdout)
        if vendor is not None:
            ignored = re.findall(r'unrecognized parameter \(([^)]+)\)', result.stdout.lower())
            expected = [] if b'Xknee ' in vendor else ['ibvl', 'ibvl', 'tbv1', 'tbv1']
            if sorted(ignored) != expected:
                raise RuntimeError('Vendor model compatibility changed. Review log.\n' + result.stdout)
        dc, wave = [np.loadtxt(path / name, skiprows=1)
                    for name in ('transfer.dat', 'waveform.dat')]
    np.testing.assert_allclose(dc[:, 0], np.linspace(-5, 5, 2001), atol=1e-10)
    np.testing.assert_allclose(wave[:, 0], np.arange(2001)*2e-6, atol=1e-12)
    for data in (dc, wave):
        if not np.isfinite(data).all() or np.max(abs(data[:, -1])) >= 11:
            raise ValueError('Nonfinite result or mixer at rail')
    np.testing.assert_allclose(dc[:, -1], -dc[::-1, -1], atol=2e-4)
    return dc, wave[:, 1]


def validate(results, run):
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
    fine = run(*CASES['fold'], step=.025)[1]
    delta = np.max(abs(fine - results['fold'][1]))
    if delta > .001:
        raise ValueError(f'Timestep error {delta} V')
    print(f'Gain at 43% = {gain:.4f}, max timestep difference = {delta:.6f} V')
    for r in (4500, 5000, 5500):
        row = run(*CASES['clip'], rctrl=r)[0][1001]
        print(f'{r} ohm control input, VCA gain = {-row[3]/row[0]:.3f}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='replace stored reference')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--corrected-zener', action='store_true',
                       help='apply both PSpice breakdown terms to the local model')
    modes.add_argument('--vendor-zener', action='store_true',
                       help='compare the local Diodes Inc. model against its own reference')
    args = parser.parse_args()
    if not SPICE:
        parser.error('Install ngspice or extract it under blades/.work/ng')
    WORK.mkdir(exist_ok=True)
    folder = ROOT / 'reference'
    run = simulate
    if args.vendor_zener or args.corrected_zener:
        if not ZENER.is_file():
            parser.error(f'Missing {ZENER}. See blades/spice/README.md for setup.')
        if args.corrected_zener:
            print('BZT585B5V1TQ with reconstructed IBVL and TBV1')
            folder /= 'corrected-zener'
        else:
            print('Experimental BZT585B5V1TQ comparison. ngspice ignores IBVL and TBV1.')
            folder /= 'vendor-zener'
        run = partial(simulate, vendor=vendor_deck(args.corrected_zener))
    results = {key: run(*case) for key, case in CASES.items()}
    validate(results, run)
    print(f"Full fold at +5 V input = {results['fold'][0][-1, -1]:.6f} V")
    if args.write:
        folder.mkdir(exist_ok=True)
    files = {}
    for name, (dc, wave) in results.items():
        files[name] = ('audio_V,j3_V,gaincv_V,clip_V,stage1_V,stage2_V,out_V', dc)
    files['sine'] = ('time_s,' + ','.join(k+'_V' for k in CASES),
                     np.column_stack([np.arange(2001)*2e-6, *(w for d, w in results.values())]))
    for name, (header, data) in files.items():
        # Keep a compact set of checkpoints for the optional vendor comparison.
        if args.vendor_zener or args.corrected_zener:
            data = data[::10]
        target = folder / (name + '.csv')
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
