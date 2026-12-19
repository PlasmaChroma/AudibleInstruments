"""Replay Blades' High-rate output conversion and compare rail guards offline."""
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from scipy import signal

from board import ROOT, WORK, save


def traces(path, rate):
    src = ROOT.parent/'src/Blades'
    header = (src/'engine.hpp').read_text()
    line = 'double mainOut = mixer(a + mix * (b - a), mainState);'
    assert header.count(line) == 1
    (path/'tapped.hpp').write_text(header.replace(line, line+'\n capture(a,b,mainOut);'))
    exe = path/'capture'
    subprocess.run(['g++', '-O3', '-std=c++11', '-funsafe-math-optimizations',
                    '-I'+str(path), '-I'+str(src), ROOT/'tests/overshoot.cpp', '-o', exe], check=True)
    frames = []
    for voice in range(16):
        raw = subprocess.check_output([exe, str(rate), str(voice)])
        frames.append(np.frombuffer(raw, dtype=float).reshape(8192, 4, 3))
    x = np.array(frames)
    return x[:, :, :3].reshape(16, -1, 3), x[:, :, 3]


def design(rate, ripple, rejection, corner):
    order = 10 if rate == 48000 else 12
    sos = signal.ellip(order, ripple, rejection, corner, fs=3*rate, output='sos')
    sos[0, :3] *= 10**(ripple/20)
    return sos.astype('f').astype(float)


def guard(x, width):
    if not width:
        return np.clip(x, -12., 12.)
    a = abs(x)
    d = np.maximum(12+width-a, 0.)
    return np.where(a <= 12-width, x, np.copysign(12-d*d/(4*width), x))


def compare(rate, outputs):
    # Evaluate each port separately. Periodic FFT interpolation of the same
    # host signal isolates the additional error from host-rate limiting.
    n = outputs.shape[1]
    bins = int(20000*n/rate)+1
    for width in (0., .5, 1., 1.5, 2.):
        y = guard(outputs, width)
        errors = []
        for factor in (8, 16):
            total = 0.
            for original, actual in zip(outputs, y):
                up = signal.resample(original, n*factor, axis=0)
                ref = np.fft.rfft(guard(up, width), axis=0)[:bins]/factor
                delta = np.fft.rfft(actual, axis=0)[:bins]-ref
                total += 2*np.sum(abs(delta[1:])**2)
            errors.append(np.sqrt(total/(outputs.size*n)))
        yield [rate, width, np.mean(abs(outputs)>12-width), abs(y).max(),
               np.sqrt(np.mean((y-outputs)**2)), *errors]


def candidates(rate, x, y):
    # Round to float like shelves::SOSCoefficients. Read the actual decimal
    # constants for the baseline, including the original rounding.
    import re
    text = (ROOT.parent/'src/Shelves/aafilter.hpp').read_text()
    table = text.split(f'kFilter{rate}x3[')[-1].split('};')[0]
    coeff = np.array(re.findall(r'-?\d+\.\d+e[+-]\d+', table), 'f').reshape(-1, 5)
    stock = np.insert(coeff, 3, 1., axis=1).astype(float)
    assert len(stock) == (5 if rate == 48000 else 6)
    grid = np.linspace(0, 1.5*rate, 32769)
    for ripple in (.1, .075, .05, .025, .01):
        for rejection in (100, 105, 110, 115, 120):
            for corner in range(20000, 23500, 250):
                baseline = (ripple, rejection, corner) == (.1, 100, 20000)
                sos = stock if baseline else design(rate, ripple, rejection, corner)
                f, h = signal.sosfreqz(sos, grid, fs=3*rate)
                db = 20*np.log10(np.maximum(abs(h), 1e-20))
                stop = max(db[f >= rate-20000])
                if stop > -99.89:
                    break
                band = db[f <= 20000]
                assert np.ptp(band) < .101
                z = signal.sosfilt(sos, x, axis=1)
                if baseline:
                    np.testing.assert_allclose(z[:, 2::3], y, atol=1e-8, rtol=0)
                for phase in (2, 1, 0):
                    v = abs(z[:, phase::3])
                    yield [rate, ripple, rejection, corner, phase, np.ptp(band), stop,
                           v.max(), np.sum(v>12), np.sqrt(np.mean(np.maximum(v-12, 0)**2))]


if __name__ == '__main__':
    WORK.mkdir(exist_ok=True)
    summary, guards = [], []
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        for rate in (48000, 44100):
            x, y = traces(Path(tmp), rate)
            if rate == 48000:
                np.testing.assert_allclose(abs(y[9, :, 0]).max(), 15.62891, atol=.001)
            rows = np.array(list(candidates(rate, x, y)))
            assert tuple(rows[0, 1:5]) == (.1, 100, 20000, 2)
            print(rate, 'internal peak', abs(x).max(), 'trials', len(rows))
            for name, subset, col in [('stock', rows[:1], 7), ('peak', rows, 7),
                                      ('fixed_phase', rows[rows[:, 4] == 2], 7),
                                      ('fewest_clips', rows, 8), ('least_error', rows, 9)]:
                summary.append([name, *subset[subset[:, col].argmin()]])
            guards.extend(compare(rate, y))
    save('overshoot-filters', 'selection,rate,ripple_dB,rejection_dB,corner_Hz,phase,measured_ripple_dB,'
         'stop_max_dB,peak_V,over_count,clip_rms_V', summary)
    save('overshoot-guards', 'rate,half_width_V,fraction_affected,peak_V,change_rms_V,error8_V,error16_V', guards)
