# Blades CPU and numerical checks

The [benchmark](benchmark.cpp) loads the built plugin through a headless Rack SDK host. Raw timings for [the original at b96abad](../reference/cpu-before.csv) and [the optimized engine](../reference/cpu-after.csv) include minimum, median and maximum batch times as percentages of one thread's real-time budget. A result of 100% means processing one second of audio took one second. Each Blades voice includes two complete filter paths.

## Adaptive integration

The [mono measurements](../reference/cpu-mono.csv) compare the fixed two-step engine at b5927de with adaptive integration. Run the benchmark with `--mono` to repeat these six cases. Values are median percentages of one thread's real-time budget.

| Rate | Patch | Fixed | Adaptive | Time saved |
| --- | --- | ---: | ---: | ---: |
| 48 kHz | Default | 4.39% | 3.36% | 24% |
| 48 kHz | Pitch | 4.60% | 3.58% | 22% |
| 48 kHz | All CV | 4.96% | 4.39% | 12% |
| 96 kHz | Default | 5.13% | 3.54% | 31% |
| 96 kHz | Pitch | 6.08% | 4.77% | 22% |
| 96 kHz | All CV | 6.62% | 5.72% | 14% |

Each filter uses one full trapezoidal step when its cutoff period spans at least 96 internal samples and the resonance control voltage is below 0.75 V. This saves one nonlinear feedback solve. At 48 kHz the cutoff boundary is 1.5 kHz. Above either limit the original two half steps retain resolution near limiting and self-oscillation. The oversampling rate stays fixed. Every voice uses the same rule, so adding cables or voices does not change solver selection for existing voices.

The [audio comparison](../analysis/compare_performance.py) measures the difference across all three outputs at five rates from 44.1 to 192 kHz. Against b5927de the largest relative RMS errors were −97.0 dB for a steady 379 Hz cutoff, −76.4 dB for the modulated patch, −71.2 dB while crossing the cutoff boundary at 733 Hz and −77.0 dB while crossing the resonance boundary at 541 Hz. The largest instantaneous difference was 20.7 mV in the modulated patch. These are measured differences for specific patches. They do not establish audibility or a universal error bound.

## Earlier fixed-step results

Default knobs, 48 kHz. Other modules use the same build as optimized Blades.

| Module | 1 voice | 4 voices | 8 voices | 16 voices |
| --- | ---: | ---: | ---: | ---: |
| Blades before | 7.47% | 29.94% | 62.22% | 120.97% |
| Blades after | 4.30% | 17.45% | 34.23% | 70.34% |
| Ripples V2 circuit | 1.48% | 6.26% | 11.88% | 23.62% |
| Ripples V2 economy TPT | 0.63% | 0.95% | 1.73% | 3.39% |
| Shelves | 0.71% | 2.63% | 5.08% | 10.03% |

The Blades stress patch with all CV inputs at 16 voices went from 101.11% to 77.87% at 48 kHz and from 134.21% to 100.79% at 96 kHz. The 96 kHz run ranged from 98.53% to 103.59%. That leaves no dependable margin for other modules or scheduling. Four voices at 96 kHz used 25.09% in this patch.

## Conditions

- Linux x86-64, Intel Core Ultra 7 165H, CPU 0 affinity, GCC 13.3, normal plugin build. Denormals flushed to zero. No GUI, audio driver, cable scheduling or other Rack modules. Timings include signal generation, port writes and the module process callback.
- All outputs connected. Audio goes to the first audio input at 5 V peak. Each channel reads a different phase of the same sine, with 37 cycles per 4096 frames. The pitch patch adds a common 2 V peak sine at 7 cycles per 4096 frames to both Blades pitch inputs, Ripples V/oct or Shelves global frequency. The normalled second input remains unpatched. Default cutoffs and filter functions differ across models.
- Blades alone also gets the all-CV stress test with different frequencies on all 11 modulation inputs. The CV signals are mono broadcasts. The FM, resonance and routing attenuverters are at +75%.
- Each case warms up for 4096 frames. The median covers five batches of max(8192, 65536 / voices) frames. These are throughput measurements. Short processing spikes, the CPU scheduler, power settings and other hosts can change real-time behavior.

## Where the time went

Sampling a standalone 48 kHz default patch with SIGPROF placed about two thirds of the original instruction samples in the implicit limiter. The lookup changes made the largest difference there. In exploratory single-voice tests, optimizing the searches and caching the previous drive integral reduced processing from about 1.53 to 0.93 microseconds per default frame. Fast math alone contributed little at constant controls. With changing controls, the math prototype reduced about 1.15 to 1.04 microseconds per frame before the remaining optimizations. These intermediate figures are indicative. The tables above use the actual plugin.

- A two-dimensional table estimates the segment for the BP feedback solve. The solver verifies the original double-precision residual and searches the neighboring segment or bisects on a miss. The output stage uses a separate direct index where the internal rate is known.
- The drive tail uses a coarse index and one correction. The drive antiderivative retains the preceding endpoint and recomputes it when fold weights change. Input 2 skips its upsampler until the first nonzero sample. After that it retains normal filter history.
- A 1/32-octave table and a local fourth-degree polynomial evaluate powers of two, with library fallback outside the table. Drive gain uses cubic interpolation. The tangent expansion includes terms through degree 11 and falls back to the library beyond its tested interval. Compiler flags, oversampling factors and solver step counts are unchanged.
- New read-only tables add about 130 KiB shared across voices. They are initialized at plugin load. No table construction or allocation is required in the audio callback.
- Further work could share coefficient calculations across voices receiving identical mono CV, subject to preserving each voice's control history when cables change. SIMD across voices is also worth measuring. The independent nonlinear search paths make the speedup uncertain. Ripples TPT's four-lane scaling gives a useful reference.

## Reproduce

Run from the repository root with the sibling Rack SDK. The benchmark uses Rack engine internals only in the standalone host. Select an available CPU core if CPU 0 is unavailable.

```sh
mkdir -p blades/.work
make -j4
g++ -std=c++11 -O3 -I../Rack-SDK/include -I../Rack-SDK/dep/include blades/tests/benchmark.cpp ./plugin.so -L../Rack-SDK -lRack -o blades/.work/benchmark
LD_LIBRARY_PATH=../Rack-SDK taskset -c 0 blades/.work/benchmark > blades/.work/cpu.csv
g++ -std=c++11 -O3 -march=nehalem -funsafe-math-optimizations blades/tests/math.cpp -o blades/.work/math
blades/.work/math
python3 blades/analysis/compare_performance.py
python3 blades/analysis/modulation.py --reuse
python3 blades/analysis/validate.py --strict
```

The [numerical sweep](math.cpp) measured maximum relative errors of 1.25 × 10⁻¹² for exp2 and 6.42 × 10⁻⁹ for prewarping. Maximum absolute errors were 1.15 × 10⁻¹⁰ for drive gain and 1.78 × 10⁻¹⁵ V for limiter interpolation with the release math flags. The separate [audio comparison](../analysis/compare_performance.py) compares b96abad and b5927de and drives a one-second modulated two-tone patch, including input switching, at five host rates. The largest sample difference across all three outputs was 1.27 × 10⁻¹⁰ V. These bounds describe the tested inputs. Free-running oscillators can accumulate phase differences over time.

## Board model update

The fitted folder uses the same table dimensions. The first 1024 intervals
have an exact width of 1/128 V. Multiply by 128 there and keep the division
in the logarithmic tail. The routing coefficient is set during initialization.
No TI or experimental VCA solver runs on the audio thread.

The [headless mono benchmark](../reference/cpu-board.csv) compares 9dc1347
and the revised plugin. Four passes per version used core 7, alternating
ABBA and BAAB with A as the earlier build. Each result is the median of
five timed batches. Across six cases the average changed from 6.31% to
6.25% of a single thread. The 48 kHz default went from 4.68% to 4.56%.
At 96 kHz with all controls changing, the mean rose from 8.82% to 8.90%.
Other simulations ran concurrently, so these small differences do not
establish a speedup. Use the paired runs for comparison within this session.

## Output overshoot and rail guards

Keep the existing High coefficients and ±12 V Rack guard. The largest
observed spike happens after the modeled output stage, during conversion
to the host rate. No hardware measurement establishes a preferred knee
for this digital artifact.

From blades, with g++, NumPy and SciPy (tested with 1.11.4), run
`python3 analysis/overshoot.py`. The [runner](../analysis/overshoot.py)
inserts a temporary measurement tap before downsampling and compiles the
[stress probe](overshoot.cpp). It replays the Rack test's all-controls-at-
maximum, ±10 V modulation stimulus from reset for 8192 frames on each
of 16 voices. Each rate contributes 393216 output samples across three
ports. Results cover High at the two 3× rates. The probe uses a fresh
engine for each voice, without the Rack wrapper or its output guard.
The exact stored coefficients replay the compiled output within 10 nV.

| Host | Internal peak | Host peak | Lowest tested peak | Samples above 12 V, stock → lowest peak |
|---|---:|---:|---:|---:|
| 48 kHz | 10.00 V | 15.63 V | 15.31 V | 1631 → 1666 |
| 44.1 kHz | 10.23 V | 14.29 V | 14.16 V | 976 → 1048 |

[Filter sweep](../reference/overshoot-filters.csv) compares elliptic
designs with the existing section counts, unity DC gain and all three
decimation phases. The 222 and 156 combinations respectively retain
≤0.101 dB ripple through 20 kHz and ≥99.89 dB rejection above host
rate minus 20 kHz on a 32769-point grid. Alternative phases change
timing. At 48 kHz, keeping the original phase gave a best peak of
15.38 V. The original design minimized RMS voltage removed by clipping
at that rate. At 44.1 kHz, a phase change reduced that metric by 1%.

[Guard sweep](../reference/overshoot-guards.csv) compares hard clipping
with a quadratic transition from 12−w to 12+w volts in magnitude,
reaching a flat 12 V ceiling. The transition matches the slopes at both
ends. A half-width of 0.5 V reduced the 48 kHz in-band error from
40.22 to 39.90 mV RMS while increasing the fraction of samples changed
from 0.415% to 0.673%. At 44.1 kHz the error fell from 23.79 to
23.64 mV. Wider knees changed more of the signal.

Here error compares each guard with its own 16× interpolated version.
Use periodic FFT interpolation, apply the same transfer, then compare
complex spectra above DC through 20 kHz. This isolates aliasing
introduced by applying the guard at host rate. The 8× and 16× RMS
estimates agree within 0.02 mV. This does not measure total engine
aliasing, fidelity to an analog module or perceived distortion. The
largest magnitude in the separate six Rack transient patches across
five rates and three qualities was 8.77 V, below every tested knee.
