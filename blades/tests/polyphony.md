# Blades polyphonic processing

Blades still processes up to 16 independent dual-filter voices with the
same quality selection, internal rates, triangular drive integration and
Rack voltage guards. The [CPU sweep](../reference/cpu-polyphony.csv)
compares the plugin at `25d4ccd` with the optimized build on the same host.
Values are percentages of one core's real-time budget. Each cell shows
before → after at 16 voices.

| Rate | Quality | Default | Pitch | All CV | Poly pitch | Poly all CV |
|---|---|---:|---:|---:|---:|---:|
| 48 kHz | High | 51.3 → 40.1 | 57.1 → 38.9 | 72.7 → 40.6 | 57.7 → 45.7 | 73.0 → 59.3 |
| 48 kHz | Balanced | 35.6 → 27.5 | 41.9 → 29.1 | 50.6 → 29.4 | 42.2 → 33.5 | 51.6 → 42.0 |
| 48 kHz | Economy | 16.3 → 10.9 | 21.1 → 12.9 | 26.2 → 13.0 | 21.3 → 16.8 | 27.0 → 22.2 |
| 96 kHz | High | 60.6 → 41.0 | 76.6 → 50.8 | 93.3 → 49.3 | 76.8 → 62.1 | 96.1 → 77.9 |
| 96 kHz | Balanced | 46.4 → 31.6 | 59.6 → 39.9 | 74.4 → 39.1 | 61.4 → 52.0 | 76.9 → 65.5 |
| 96 kHz | Economy | 29.1 → 17.3 | 41.5 → 25.6 | 49.3 → 22.9 | 42.1 → 33.7 | 50.9 → 41.7 |

Across the three qualities at 48 and 96 kHz, the median reduction in
processing time was 13.6% at one voice, 26.9% at four and 31.2% at 16.
All 78 combinations improved on this host. At 16 voices in High at
96 kHz, broadcasting all CV saved 47% of the original processing time.
With independent modulation on every input the saving was 19%, leaving
little headroom for other modules on the same thread. Timing varies
with host load and CPU frequency.

## What can be shared

- The [Rack callback](../../src/Blades.cpp) groups voices that start in
  the same frame with common controls. The first voice computes one
  set of coefficients per internal tick. Other voices consume these
  in the same host frame. All voices retain their own signal history,
  including drive integrals, oscillation transitions, charge compensation,
  input normals, resampling and indicator levels.
- With polyphonic pitch, FM or resonance, each voice tunes its own
  filters. Drive, mode and routing can still share a schedule. A
  polyphonic drive, mode or routing cable makes all controls independent.
  When splitting a group the module copies the previous control history
  before processing the first new sample.
- New voices form a fresh group. After 64 frames of common controls the
  input delay and interpolation history have flushed. The module can then
  merge groups only if recursive control states and fractional clock phases
  agree exactly. If these conditions never hold, separate processing
  continues. This matters for Balanced at 88.2 and 96 kHz.

The [engine](../../src/Blades/engine.hpp) precomputes Lagrange weights
and drive gain polynomial coefficients, groups the three output filters
in one pass through the Shelves cascade, and indexes precomputed slopes
for the output limiter. The BP limiter uses a coarse charge estimate
for small capacitances to predict the table segment. It still checks
the original voltage equation and bisects when necessary. This keeps
the search local to each voice because adjacent voices can take different
branches. The additional lookup tables are shared across voices. No
allocation or worker threads are needed in the audio callback.

## Audio checks

The [Rack test](polyphony.cpp) renders 2,434,752 samples across three
outputs, six host rates from 8 to 192 kHz, all initial qualities and
live quality changes. It changes voice counts, switches the IN 2 normal,
moves all knobs, toggles SHIFT and switches between broadcast CV,
independent tuning and independent CV. A second module receives the
same voltages over separate CV channels, forcing independent processing.

- Maximum deviation between grouped and independent processing was
  4.66 × 10⁻¹⁰ V. The original plugin and the optimized build differed
  by at most 18.24 µV with relative RMS error of −151.2 dB. The
  interpolation and limiter arithmetic changed rounding. These results
  cover the tested sequence. Free-running oscillators can drift over time.
- The [math tests](math.cpp) check all interpolation phases against
  direct Lagrange interpolation and the limiter against an independent
  binary search. The largest limiter difference was below 10⁻¹⁵ V.
- All 698 bounded circuit and DSP checks passed, along with the 290
  modulation sideband comparisons, standalone engine tests and Rack
  integration checks. The original oversampling and quality settings
  remain in effect.

## Reproduction

Build the original plugin from `25d4ccd` and save a copy outside the
build tree. Build the current plugin with the same Rack SDK and compiler.
From the repository root run the [comparison](../analysis/polyphony.py)
with the saved plugin path. Omit `--cpu` for just the audio checks.

```sh
make -j4
python3 blades/analysis/polyphony.py /path/to/before.so --cpu 0
```

The [benchmark](benchmark.cpp) uses `--poly`, Linux CPU 0, a Core Ultra
7 165H and the headless Rack SDK. Each patch warms for 4,096 frames and
then runs five batches of max(8,192, 65,536 / voices) frames. The order
is original, optimized, optimized, original. Average the two run medians
for each build and patch. Times include signal generation and port writes.
The harness writes `blades/.work/cpu-polyphony.csv`.

Default uses the noon patch. Pitch drives both V/oct ports with one sine.
Poly pitch offsets the first V/oct input by 0.03 V per voice. All CV uses
11 different sine modulators broadcast to all voices. Poly all CV also
offsets their phases between voices. Every patch drives IN 1 with a
5 V peak sine at a different phase per voice and leaves IN 2 unpatched.
The sweep measures sustained throughput. It excludes the UI, other
modules, cable scheduling, audio driver overhead and transient CPU spikes.
