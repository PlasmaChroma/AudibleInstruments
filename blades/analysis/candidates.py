"""Compare two temporary DSP variants without rebuilding or changing the plugin."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import wave

import numpy as np

from board import ROOT, WORK, save


def variant(path, name):
    src = ROOT.parent/'src'
    target = path/'Blades'
    target.mkdir(exist_ok=True)
    for file in ('drive_table.inc', 'resampling.hpp'):
        shutil.copy(src/'Blades'/file, target)
    engine = (src/'Blades/engine.hpp').read_text()
    if name == 'soft':
        # Preserve the original filter limiter. Only recompute the drive
        # transfer and its two piecewise-linear integrals.
        data = np.loadtxt([line.strip('{},\n') for line in (target/'drive_table.inc').read_text().splitlines()[1:]],
                          delimiter=',')
        x = data[:, 0]
        current = x/30
        u = x*(1-.01545*current**2/(.036**2+current**2))/(1+(current/.548)**8)**.125
        with (target/'trial.inc').open('w') as out:
            for row in zip(x, *(np.interp(u, x, y) for y in data.T[1:])):
                out.write('{%.12g, %.12g, %.12g},\n' % row)
        engine = engine.replace('struct CurveData {', '''static constexpr CurvePoint trial[] = {
#include "trial.inc"
};
struct CurveData {''')
        # The packed segment coefficients feed both primitives and the
        # direct drive lookup. Preserve the original limiter junction table.
        engine = engine.replace('const auto& a = curve[i-1];\n\t\t\tconst auto& b = curve[i];',
                                'const auto& a = trial[i-1];\n\t\t\tconst auto& b = trial[i];')
        # Only the drive curve changes. Keep both copies of the BP
        # residual on the original curve for the fast and fallback solves.
        engine = engine.replace('junction[i] = {b.clip, charge(b.clip), b.input - b.clip};',
                                'junction[i] = {curve[i].clip, charge(curve[i].clip), curve[i].input - curve[i].clip};')
        assert 'junction[i] = {curve[i].clip' in engine
        assert 'const auto& b = trial[i];' in engine
    if name == 'phase':
        # Test the change in damping slope derived from IC16 transistor
        # onset at 100 and 18000 Hz, keeping the LF calibration fixed.
        offset = 'damping -= hz / 16e6'
        if engine.count(offset) != 1:
            raise ValueError('Check filter model')
        engine = engine.replace(offset, 'damping -= hz * 2.16e-7;\n\t\t'+offset)
    (target/'engine.hpp').write_text(engine)
    subprocess.run(['g++', '-std=c++11', '-O3', '-march=nehalem', '-funsafe-math-optimizations',
                    '-I'+str(path), '-I'+str(src/'Blades'), ROOT/'tests/refinement.cpp', '-o', path/name], check=True)


def test(path, rate, quality, patch, name):
    raw = subprocess.check_output([path/name, str(rate), str(quality), str(patch)])
    data = np.frombuffer(raw, dtype=np.float64)
    if len(data) != 2*(rate//5)+1 or not np.isfinite(data).all():
        raise ValueError('Invalid probe result')
    y, drive = data[1:].reshape(2, -1)[:, -rate//10:]
    spectrum = abs(np.fft.rfft(y-y.mean()))*np.sqrt(2)/len(y)
    bins = {0: (1000, 2000, 3000), 1: (4000, 3000, 6000), 2: (1000, 2000, 4000), 6: (1000, 1500, 3500)}
    products = spectrum[np.array(bins[patch])//10] if patch in bins else ['', '', '']
    internal = abs(np.fft.rfft(drive))*np.sqrt(2)/len(y)
    taps = internal[np.array(bins[patch])//10] if patch in bins else ['', '', '']
    return [100*data[0]/.2, np.std(y), np.ptp(y), spectrum.argmax()*10, *products, *taps], y


def listen(examples):
    # Coherent 100 ms windows. Repeat at fixed gain, tapering the ends.
    audio = []
    for y in examples:
        clip = np.tile(y, 10)
        fade = np.sin(np.linspace(0, np.pi/2, 960))**2
        clip[:960] *= fade
        clip[-960:] *= fade[::-1]
        audio.extend([clip, np.zeros(12000)])
    samples = np.concatenate(audio)
    with wave.open(str(WORK/'drive-ab.wav'), 'wb') as out:
        out.setparams((1, 2, 48000, 0, 'NONE', 'NONE'))
        out.writeframes((samples*(14000/max(abs(samples)))).astype('<i2').tobytes())


def main(path):
    names = ['stock', 'soft', 'phase']
    for name in names:
        variant(path, name)
    rows, examples = [], []
    for rate in (48000, 96000):
        for q, quality in enumerate(('High', 'Balanced', 'Economy')):
            for p, patch in enumerate(('sine', 'pair', 'mod', 'onset', 'osc', 'sweep', 'offset')):
                samples = {n: [] for n in names}
                for order in (names, names[::-1], names, names[::-1]):
                    for n in order:
                        metrics, output = test(path, rate, q, p, n)
                        if rate == 48000 and q == 0 and p < 3 and n != 'phase' and not samples[n]:
                            examples.append(output)
                        samples[n].append(metrics)
                for name, values in samples.items():
                    cpu = np.median([v[0] for v in values])
                    rows.append([rate, quality, patch, name, cpu, *values[0][1:]])
    listen(examples)
    save('refine-dsp', 'rate,quality,patch,variant,cpu_percent,rms_V,span_V,dominant_Hz,carrier_V,product1_V,product2_V,drive_carrier_V,drive_product1_V,drive_product2_V', rows)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        main(Path(tmp))
