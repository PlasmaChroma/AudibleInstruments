"""Quantify Blades prototype errors. Run from any directory with the local Zener model."""
import argparse
import csv
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import re
import subprocess
import tempfile

import numpy as np

from drive import ROOT, WORK, SPICE, ZENER, vendor_deck
import filter as core

RATES = (44100, 48000, 88200, 96000, 192000)
RESULTS = []


def record(test, case, unit, reference, actual, error, tolerance=None):
    if not np.isfinite([reference, actual, error]).all():
        raise ValueError((test, case, 'nonfinite measurement'))
    status = 'measure' if tolerance is None else 'pass' if abs(error) <= tolerance else 'miss'
    RESULTS.append([test, case, unit, reference, actual, error, tolerance, status])


def signal(n):
    # Per channel: audio, cutoff Hz, resonance, mode, drive, physical fold.
    # Last three fields: routing, IN2 patched, SHIFT.
    return np.tile([0., 1000, .45, 0, .43, 0] * 2 + [0, 0, 0], (n, 1))


def render(path, frame, rate, factor=0):
    raw = subprocess.check_output([path / 'probe', str(rate), str(factor)], input=frame.tobytes())
    y = np.frombuffer(raw, dtype=np.float64).reshape(len(frame), {-1: 1, -2: 10}.get(factor, 3))
    if not np.isfinite(y).all() or np.max(abs(y)) > 30:
        raise ValueError('Unbounded DSP output')
    return y.T


def periods(t, y, reconstruct=False):
    k = np.flatnonzero((y[:-1] < 0) & (y[1:] >= 0))
    edges = t[k] - y[k] * (t[k+1] - t[k]) / (y[k+1] - y[k])
    if len(edges) < 57:
        raise ValueError('Could not measure 50 cycles')
    def window(start, end):
        times = np.linspace(start, end, 25*256, endpoint=False)
        if reconstruct:
            # At 144 kHz an 18 kHz oscillator has only eight samples per
            # period. Reconstruct intersample peaks with a Lanczos kernel.
            pos = times / t[1]
            index = np.floor(pos).astype(int)[:, None] + np.arange(-31, 33)
            offset = pos[:, None] - index
            weights = np.sinc(offset) * np.sinc(offset/32)
            samples = (weights*y[index]).sum(axis=1)/weights.sum(axis=1)
        else:
            samples = np.interp(times, t, y)
        return np.array([25 / (end-start), np.ptp(samples)])
    a, b = window(edges[-57], edges[-32]), window(edges[-32], edges[-7])
    np.testing.assert_allclose(a, b, rtol=.002)
    return b


def oscillators(path):
    for hz in (100, 440, 880, 1000, 5500, 10000, 14000, 18000):
        samples = []
        for resolution in (96, 192):
            dt = 1 / (resolution * hz)
            t, bp = core.run(path, 'corrected', hz, 10**(-1/.66),
                f'tran {dt} {200/hz} 0 {dt}\nlinearize v(bp)\nwrdata response.dat v(bp)',
                source=f'pulse(0 2 1u 100n 100n {.1/hz} 10)')
            samples.append(periods(t, bp))
        freq, amp = samples[-1]
        np.testing.assert_allclose(samples[0][0], freq, rtol=.00028)
        np.testing.assert_allclose(samples[0][1], amp, rtol=.002)
        for rate in RATES:
            os = 3 if rate <= 48000 else 2 if rate <= 96000 else 1
            internal = rate * os
            t = np.arange(int(230 * internal / hz)) / internal
            f = signal(len(t))
            f[:, 0] = 2. * (t < .1 / hz)
            f[:, 1:4] = hz, 1., .5
            _, band, _ = render(path, f, internal, 1)
            actual, level = periods(t, band, reconstruct=True)
            label = f'{hz}Hz@{rate}'
            record('osc_pitch', label, 'cents', freq, actual, 1200*np.log2(actual/freq), 5)
            record('osc_pp', label, '%', amp, level, 100*(level/amp-1), 2)
        print('oscillator', hz, freq, amp, flush=True)


def spice(path, deck, analysis, *, init=""):
    (path / '.spiceinit').write_text('set ngbehavior=ps\n' + init)
    (path / 'patch.lib').write_text(deck)
    (path / 'compare.cir').write_text(
        'Blades validation\n.include spice/models/analog.lib\n'
        '.temp 27\n.options gmin=1e-10 reltol=1e-5 abstol=1p vntol=1u\n' + '.include patch.lib'
        + '\n.control\nset wr_singlescale\nset numdgt=14\n' + analysis + '\nquit\n.endc\n.end\n')
    data = path / 'measure.dat'
    data.unlink(missing_ok=True)
    r = subprocess.run([SPICE, '-b', 'compare.cir'], cwd=path, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    if r.returncode or not data.exists() or any(token in r.stdout.lower()
            for token in ('error', 'aborted', 'unrecognized parameter')):
        raise RuntimeError(r.stdout[-2000:])
    values = np.loadtxt(data)
    if not np.isfinite(values).all():
        raise ValueError('Nonfinite measurement')
    return values.T


def model_library():
    drive = vendor_deck(True).decode()
    mix = (ROOT / 'spice/subcircuits/mix.lib').read_text()
    # All Zeners share one model. Retain D21/D24 and the four-diode output stack.
    extra, count = re.subn(r'^D(\d+ .*?) z5v1$', r'XD\1 BZT585B5V1T',
                           core.CORE + '\n' + mix, flags=re.M)
    if count != 6:
        raise ValueError('Check limiter topology')
    return drive + '\n' + extra + '\nVp pos 0 5\nVn neg 0 -5\n'


def fold_turns(path):
    deck = model_library() + 'Vin in 0 0\nXd in 0 pos neg out drive1 drive=1 fold=1'
    x, reference = spice(path, deck, 'dc Vin -.45 .45 .000025\nwrdata measure.dat v(out)')
    rx, reverse = spice(path, deck, 'dc Vin .45 -.45 -.000025\nwrdata measure.dat v(out)')
    np.testing.assert_allclose(rx[::-1], x, atol=1e-10)
    np.testing.assert_allclose(reverse[::-1], reference, atol=.0001)
    frame = signal(len(x))
    frame[:, 0], frame[:, 4:6], frame[:, 6] = x, 1., 5/2.2
    actual, = render(path, frame, 48000, -1)

    def turns(y):
        indices = np.flatnonzero(np.diff(np.sign(np.diff(y)))) + 1
        if len(indices) != 4:
            raise ValueError('Expected two positive and two negative turns')
        return x[indices]
    for i, (a, b) in enumerate(zip(turns(reference), turns(actual))):
        record('fold_turn', i, '%', a, b, 100*(b/a-1), 1)


def db(x):
    return 20*np.log10(np.maximum(abs(x), 1e-15))


def mixers(path):
    # Probe the physical knob positions with a 1 Hz linearized AC stimulus.
    for knob in np.linspace(0, 1, 9):
        for index, name in enumerate(('LP', 'BP', 'HP')):
            taps = ['0', '0', '0']
            taps[index] = 'stim'
            lp, bp, hp = taps
            deck = model_library() + f'''Vstim stim 0 dc 0 ac 1
Xm {hp} {bp} {lp} pos neg 0 tap morph knob={knob}
Xr {lp} {bp} {hp} pos neg 0 normal main routing knob={knob}
Rload normal 0 30k'''
            _, mode, _, normal, _, main, _ = spice(path, deck,
                'ac lin 3 1 3\nwrdata measure.dat v(tap) v(normal) v(main)')
            weights = [y[0] for y in (mode, normal, main)]
            f = signal(1)
            f[:, 3] = f[:, 12] = knob
            expected = render(path, f, 48000, -2)[:9].reshape(3, 3)[:, index]
            for j, port in enumerate(('morph', 'normal', 'main')):
                source = name if j == 0 else ('raw', 'out1', 'out2')[index]
                if j == 2 and index == 0 or j == 1 and index == 2:
                    continue
                label = f'{source}@{knob:.3f}'
                a, b = weights[j], expected[j]
                if abs(b) < 1e-8:
                    record(port+'_null', label, 'V/V', a, b, b-a)
                else:
                    if a*b < 0:
                        raise ValueError('Inverted path ' + label)
                    record(port, label, 'dB', a, b, db(b/a), .25)


def patch(mode, route, patched, source):
    # Symmetric channel 2. Force both frequency control pins and damping
    # controls so calibration is independent of the signal-path comparison.
    deck = model_library() + f'''Vin raw 0 {source}
Xroute raw a b pos neg 0 normal main routing knob={route}
'''
    for i, (audio, out, hz) in enumerate([('raw', 'a', 2000), ('0' if patched else 'normal', 'b', 4000)]):
        deck += f'''Xdrive{i} {audio} 0 pos neg drive{i} drive1 drive=.43 fold=0
Vf{i} freq{i} 0 {core.voltage(hz*2*np.pi*core.RC)}
Vr{i} res{i} 0 .45
Xfilter{i} drive{i} freq{i} res{i} hp{i} bp{i} lp{i} filter1
Xmode{i} hp{i} bp{i} lp{i} pos neg 0 {out} morph knob={mode}
'''
    return deck


def patch_frame(t, mode, route, patched, audio):
    f = signal(len(t))
    f[:, 0], f[:, 1], f[:, 7] = audio, 2000, 4000
    f[:, 3] = f[:, 9] = mode
    f[:, 12], f[:, 13] = route, patched
    return f


def patches(path, select=None):
    for name, route, patched in [('single', 0, 0), ('parallel', .5, 0),
                                  ('series', 1, 0), ('external', .5, 1)]:
        if select and select != name:
            continue
        for mode in (0., .5, 1.):
            deck = patch(mode, route, patched, 'dc 0 ac 1')
            freq, re, im = spice(path, deck, 'ac lin 40 250 10000\nwrdata measure.dat v(main)')
            for rate in RATES:
                audio = np.zeros(rate // 10)
                audio[0] = .001
                y = render(path, patch_frame(audio, mode, route, patched, audio), rate)[2]
                response = np.fft.rfft(y)[np.rint(freq/10).astype(int)] / audio[0]
                # Include the oversampling filters' delay in the external phase comparison.
                j = 3  # 1 kHz
                z = re + 1j*im
                label = f'{name}/m{mode}/1000Hz@{rate}'
                if abs(z[j]) > .01:
                    record('patch_phase', label, 'degrees', np.angle(z[j], deg=True),
                           np.angle(response[j], deg=True), np.angle(response[j]/z[j], deg=True))
                    def delay_ms(data):
                        return -1000*np.angle(data[j+1]/data[j-1])/(2*np.pi*500)
                    a, b = delay_ms(z), delay_ms(response)
                    record('patch_delay', label, 'ms', a, b, b-a)
                for hz, z, actual in zip(freq, re + 1j*im, response):
                    if hz in (250, 750, 1000, 2000, 3000, 4000, 6000, 8000, 10000) and abs(z) > .01:
                        record('patch_gain', f'{name}/m{mode}/{hz:g}Hz@{rate}', 'dB',
                               abs(z), abs(actual), db(actual/z), .25)
        if patched:
            continue
        def stats(y):
            bins = abs(np.fft.rfft(y))
            return np.array([np.std(y), np.mean(y), db(np.linalg.norm(bins[8:81:4])/bins[4])])

        for amplitude in (.1, 1., 5.):
            deck = patch(0, route, patched, f'sin(0 {amplitude} 1000)')
            def levels(step):
                t, y = spice(path, deck, f'tran 2u 10m 0 {step}u\nlinearize v(main)\nwrdata measure.dat v(main)')
                np.testing.assert_allclose(t[-1], .01)
                return stats(y[-2001:-1])
            ref = levels(.25)
            np.testing.assert_allclose(ref[0], levels(.5)[0], rtol=.002)
            t = np.arange(4800)/48000
            frame = patch_frame(t, 0, route, patched, amplitude*np.sin(2*np.pi*1000*t))
            actual = stats(render(path, frame, 48000)[2, -192:])
            label = f'{name}/{amplitude}V'
            record('patch_rms', label, 'dB', ref[0], actual[0], db(actual[0]/ref[0]))
            record('patch_bias', label, 'V', ref[1], actual[1], actual[1]-ref[1])
            record('patch_thd', label, 'dB', ref[2], actual[2], actual[2]-ref[2])
        print(name, 'patches', flush=True)


def spectral(path):
    # 100 ms windows give coherent 10 Hz bins. For a single periodic input,
    # in-band energy outside integer harmonics measures folding back into band.
    for drive, fold, name in [(.43, 0, 'clip'), (1., 1., 'fold')]:
        for rate in (*RATES, 384000, 768000):
            t = np.arange(rate//5)/rate
            frame = signal(len(t))
            frame[:, 0] = 5 * np.sin(2*np.pi*3070*t)
            frame[:, 1:6] = 18000, .2, 0, drive, fold
            y = render(path, frame, rate)[2, -rate//10:]
            spectrum = abs(np.fft.rfft(y))[1:2001] * np.sqrt(2)/len(y)
            mask = np.arange(1, len(spectrum)+1) % 307 == 0
            harmonics = np.linalg.norm(spectrum[mask])
            residual = np.linalg.norm(spectrum[~mask])
            record('nonharmonic', f'{name}@{rate}', 'dB', harmonics, residual, db(residual/harmonics))


def stress(path):
    for rate in RATES:
        t = np.arange(rate//2)/rate
        f = signal(len(t))
        # Modulate the entire series patch. Compare SHIFT to equivalent absolute pitch.
        sine = lambda hz: np.sin(2*np.pi*hz*t)
        f[:, 0] = 5*(sine(227) + sine(3101))
        f[:, 1] = 600 * 2**(3*sine(383))
        f[:, 2], f[:, 3], f[:, 4] = .6+.4*sine(199), .5+.5*sine(733), .8+.2*sine(151)
        f[:, 5], f[:, 7] = .5+.5*sine(277), np.sqrt(8*18000)*2**sine(109)
        f[:, 8:12] = .5, .3, .75, .6
        f[:, 12], f[:, 14] = .5+.5*sine(541), 1
        out = render(path, f, rate)
        # In SHIFT the 383 Hz term passes through R147/C90 before
        # reaching channel 2. Apply its complex response independently
        # to the absolute stimulus. Discard the startup transient.
        internal = rate * (3 if rate <= 48000 else 2 if rate <= 96000 else 1)
        h = 1/(1 + 2j*internal*30e3*220e-12*np.tan(np.pi*383/internal))
        f[:, 7] *= 600*2**(3*np.imag(h*np.exp(2j*np.pi*383*t)))/np.sqrt(8*18000)
        f[:, 14] = 0
        absolute = render(path, f, rate)
        delta = np.max(abs(out-absolute)[:, t>.1])
        record('shift_equivalence', rate, 'V', 0, delta, delta, 1e-6)
        # Two cascaded filters, strong overload followed by silence.
        f = signal(len(t))
        f[:, 12] = 1
        f[:, 0] = np.where(t < .1, 20, np.where(t < .2, -20, 0))
        f[:, 4:6] = 1.
        f[:, 10:12] = 1.
        recovery = np.max(abs(render(path, f, rate)[:, t > .4]))
        record('recovery', rate, 'V', 0, recovery, recovery, 1e-6)


def ac_core(path):
    # Measure the DSP BP phase crossing at an actual internal rate of 144 kHz.
    rate = 144000
    f = signal(rate//4)
    f[0, 0] = .001
    f[:, 2:4] = core.voltage(.15), .5
    for hz in (100, 1000, 10000, 18000):
        f[:, 1] = hz
        _, band, _ = render(path, f, rate, 1)
        response = np.fft.rfft(band)/.001
        freq = np.fft.rfftfreq(len(band), 1/rate)
        # Evaluate the exact sampled impulse at finer bins around resonance.
        fine = np.linspace(hz*.79, hz*1.01, 221)
        def bp_at(frequencies):
            root = np.exp(-2j*np.pi*frequencies/rate)
            return np.polynomial.polynomial.polyval(root, band)/.001
        inv = (1/bp_at(fine)).imag
        if not inv[0] < 0 < inv[-1]:
            raise ValueError('DSP crossing outside search window')
        actual = np.interp(0., inv, fine)
        ref, _ = core.response(path, 'corrected', hz, .15, 601)
        record('natural_frequency', hz, '%', ref, actual, 100*(actual/ref-1), 1)
        analysis = f'ac lin 601 {hz*.65} {hz*1.1}\nwrdata response.dat v(bp)'
        bins, re, im = core.run(path, 'corrected', hz, .15, analysis)
        reference = re + 1j*im
        peak = np.max(abs(response[(freq >= hz*.65) & (freq <= hz*1.1)]))
        if hz == 100:
            peak = np.max(abs(bp_at(bins)))
        record('peak', hz, 'dB', np.max(abs(reference)), peak, db(peak/np.max(abs(reference))), .5)


def controls(path):
    # R196 follows a 30k / 100k summing stage and sees two parallel 5k loads.
    trim = 2500 * (.3 / (.66*np.log10(2)) - 1)
    for k in np.linspace(0, 1, 9):
        deck = f'''.include spice/subcircuits/control.lib
Vn neg 0 -5
Vin input 0 0
Xfreq neg input pre fc cutoff knob={k} trim={trim}
Xreso neg input rc resonance knob={k}'''
        cv, fc, rc = spice(path, deck, 'dc Vin -1 1 .25\nwrdata measure.dat v(fc) v(rc)')
        hz = 10**(-fc/.66)/(2*np.pi*core.RC)
        ideal = 8 * (18000/8)**k
        record('knob_frequency', k, '%', hz[4], ideal, 100*(ideal/hz[4]-1))
        if k <= .75:
            record('tracking', k, 'cents', hz[-1]/hz[4], 2, 1200*np.log2(2*hz[4]/hz[-1]), 5)
        f = signal(len(cv))
        f[:, 2], f[:, 6] = k, cv
        target = render(path, f, 48000, -2)[-1]
        err = np.argmax(abs(rc-target))
        record('reso_cv', k, '% span', rc[err], target[err], 100*(target[err]-rc[err]), 1)


def group(task, probe):
    RESULTS.clear()
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        path = Path(d)
        (path / 'spice').symlink_to(ROOT / 'spice')
        (path / 'probe').symlink_to(probe)
        if task in ('single', 'parallel', 'series', 'external'):
            patches(path, task)
        else:
            TESTS[task](path)
    return RESULTS.copy()


TESTS = {test.__name__: test for test in
         (spectral, stress, controls, mixers, ac_core, fold_turns, oscillators)}
TASKS = list(TESTS) + ['external', 'single', 'parallel', 'series']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', type=int, default=3)
    parser.add_argument('--dsp-only', action='store_true', help='run spectral and modulation tests without SPICE')
    parser.add_argument('--write', action='store_true', help='refresh full results in reference/')
    parser.add_argument('--strict', action='store_true', help='fail on any proposed tolerance miss')
    args = parser.parse_args()
    if args.write and args.dsp_only:
        parser.error('Only full runs can update reference data.')
    if not args.dsp_only and (not ZENER.exists() or not SPICE):
        parser.error('See spice/README.md for ngspice and BZT585B5V1TQ setup.')
    WORK.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        PROBE = Path(d) / 'probe'
        subprocess.run(['g++', '-O3', '-std=c++11', ROOT / 'tests/probe.cpp', '-o', PROBE], check=True)
        tasks = ['spectral', 'stress'] if args.dsp_only else TASKS
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            rows = [r for batch in pool.map(group, tasks, [PROBE] * len(tasks)) for r in batch]
    target = (ROOT / 'reference' if args.write else WORK) / 'validation.csv'
    with target.open('w', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(['test', 'case', 'error_unit', 'reference', 'dsp', 'error', 'tolerance', 'status'])
        for row in rows:
            writer.writerow([f'{x:.10g}' if isinstance(x, float) else x for x in row])
    for test in sorted({row[0] for row in rows}):
        subset = [r for r in rows if r[0] == test]
        if test == 'nonharmonic':
            worst = max(subset, key=lambda r: r[5])
            print(f'{test:20} highest residual {worst[5]:.3f} dB at {worst[1]}')
            continue
        worst = max(subset, key=lambda r: abs(r[5]))
        missed = sum(r[-1] == 'miss' for r in subset)
        summary = 'diagnostic' if worst[6] is None else f'{missed:2}/{len(subset)} misses'
        print(f'{test:20} {summary}, largest |error| {abs(worst[5]):.5g} {worst[2]} at {worst[1]}')
    print(target)
    if args.strict and any(r[-1] == 'miss' for r in rows):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
