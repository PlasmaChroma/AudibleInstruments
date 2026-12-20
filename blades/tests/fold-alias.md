# Blades wavefolder antialiasing

## Production implementation

High, Balanced and Economy now use triangular drive averaging at their
existing internal rates. The [engine](../../src/Blades/engine.hpp) packs
each curve segment's starting value, half slope and two antiderivatives
for both clip and fold into 64 bytes. This costs about 60 KiB more
read-only data shared across voices. Slopes are computed once during
initialization. One lookup supplies both integrals and the transfer value.
The final segment has zero slope, so the same code handles overrange
inputs. For tiny steps the endpoint values already in hand give both
linear weights. A fold change recomputes the starting endpoint but keeps
the previous interval's completed contribution.

At 44.1 and 48 kHz native processing the drive delay exceeds the routing
target by about 0.4 sample. The prototype's linear extrapolation increased
the worst 48 kHz Economy error from 5.68 to 9.17 dB on the additional
gain sweep. Adding the quadratic term, using the spare allpass state for
the previous difference, brought that down to **2.98 dB** on the same
sweep. Higher internal rates retain linear extrapolation or the allpass
according to the delay needed. These patches informed the correction.

### Production results

The [full-fold comparison](../reference/fold-compare.csv) covers four
tones at 0.5, 1, 2 and 5 V peak per host rate and quality. Each cell
gives the median decrease in nonharmonic RMS relative to harmonic RMS
at MAIN and the number of cases improved out of 16.

| Quality | 48 kHz | 96 kHz |
|---|---:|---:|
| High | 17.27 dB (16) | 18.84 dB (16) |
| Balanced | 13.17 dB (15) | 17.39 dB (16) |
| Economy | 7.44 dB (12) | 13.11 dB (15) |

The largest increase was 1.26 dB in Economy. With routing fully left the
production ratios agreed with the prototype within 0.01 dB. The
[modulation sweep](modulation.md) passed all 290 sideband checks.
The [numerical test](../analysis/compare_performance.py) compares the
optimized High path with the prototype across five sample rates,
including simultaneous drive, fold, pitch and routing changes.

| Quality | Original 8,000 within 0.25 dB | Additional 9,600 within 0.25 dB | Previous additional passes |
|---|---:|---:|---:|
| High | 8,000 | 9,528 | 9,527 |
| Balanced | 7,676 | 9,303 | 9,007 |
| Economy | 6,201 | 7,079 | 5,923 |

### Cost

Run `python3 blades/analysis/fold_compare.py` on Linux with taskset,
NumPy, g++ and revision `9e82e3b` available. The [standalone timings](../reference/fold-cost.csv)
are nanoseconds per two-channel host frame. Rotate the three builds
through all six orders per patch. Across 108 paired measurements the
median time was 3.30% lower than the lead prototype and within 0.1%
of the original engine. The 10th and 90th percentiles of the change
against the prototype were −5.91% and +0.06%.

The [headless Rack measurements](../reference/fold-rack.csv) use the
[quality benchmark](benchmark.cpp) on CPU 0 with 1 and 16 voices,
default and all-CV patches at 48 and 96 kHz. Run the original plugin,
production twice and original again. Average the two medians for each
build, then take the median relative change over eight cases per mode.
High measured −1.5%, Balanced −2.2% and Economy +3.0%. Repeated runs
varied enough that small differences should be treated as timing noise.
An earlier run before tightening the tiny-step threshold measured
+0.9%, +1.1% and +4.2% respectively. These changes are relative to
the previous processing time. For example, the 48 kHz default Economy
patch at 16 voices rose from 15.96% to 16.43% of one core.

## Original prototype study

The following study used temporary builds based on `9e82e3b`.

## Where the aliases appear

At 48 kHz High, send a 3,070 Hz, 1 V peak sine through channel 1 at full
drive and fold, LP at 18 kHz, resonance 0.2 V and routing at zero.
Measure nonharmonic RMS relative to harmonic RMS through 20 kHz at the
filter input and MAIN. A more negative result means less unwanted energy.

| Drive method | Before filter | MAIN |
|---|---:|---:|
| Direct table lookup | −26.45 dB | −26.86 dB |
| Current interval average | −47.58 dB | −49.00 dB |
| Triangular average | −64.97 dB | −67.18 dB |

The strong unwanted components are already present before the filter.
Changing the drive integration substantially reduces them downstream.
The [earlier spectral check](response-audit.md#spectral-reference)
identifies the strongest spur as the 41st harmonic folded to 18,130 Hz.

## Method

The stock drive averages the piecewise linear curve over the line from
the previous input to the current one. Integrating the same curve a
second time gives the two integrals weighted by 1−t and t over that
interval, where t runs from 0 to 1. Sum the previous interval's rising
weight and the current interval's falling weight. The prototype caches
the previous contribution and both table integrals. For a tiny input
step, sample the curve at one and two thirds of the interval with half
weight each. This avoids subtracting nearly equal integrals and preserves
the linear response.

The linearized kernel changes from [1, 1]/2 to [1, 4, 1]/6. Its delay
increases by half an internal sample and its variance by 1/12 sample
squared. Adjust the existing drive smoothing for the variance and
subtract the realized delay from the 7.90 µs routing target. At some
rates the drive alone now exceeds the target. The `triangle` trial
clamps additional delay to zero. The `lead` trial also extrapolates
the normal feed using its previous tap for the small excess. The two
give identical results at routing zero. Neither raises the sample rate.

## Spectral sweep

The [sweep](../reference/fold-alias.csv) tests 970, 3,070, 5,090 and
7,970 Hz at 0.1, 0.5, 1, 2 and 5 V peak. High uses 44.1, 48, 88.2 and
96 kHz hosts. Balanced and Economy use 48 kHz. An additional 3,070 Hz
sweep sets the fold knob to noon. Analyze the final 100 ms of 200 ms
with coherent 10 Hz bins. The reference for harmonic magnitudes is the
stock native path at 3.072 MHz. The vector error uses the RMS norm of
harmonic magnitude differences relative to the reference norm. The
fundamental error uses the signed magnitude ratio in dB.

| Full fold, 0.5–5 V peak | Cases improved | Median reduction at MAIN | Smallest reduction |
|---|---:|---:|---:|
| High | 64/64 | 17.68 dB | 8.29 dB |
| Balanced | 15/16 | 13.17 dB | −0.09 dB |
| Economy | 12/16 | 7.44 dB | −1.26 dB |

Across all 80 full-fold High cases the fundamental moved less than
0.0024 dB relative to stock. One 0.1 V case worsened by 0.16 dB from
−122.47 dB, close to the reference floor. The harmonic magnitude error
did not consistently improve. Economy had more variation and larger
harmonic errors. The evidence favors investigating High first.

## Routing

The [Rack probe](../reference/fold-routing.csv) uses the module callback
in a headless SDK executable. The 8,000 matched gains and 9,600 additional
gains use the [same circuit sweeps](rack-audit.md). Check the 8.2 kHz
OUT 2 tone against the [existing SPICE measurements](../reference/board-depth.csv).
At 48 kHz, 1 mV peak and noon routing the error changed from +0.040 dB
to +0.522 dB with the triangular average. The lead correction brought
it to +0.033 dB. At 0.1, 1 and 5 V peak the corrected version stayed
within 0.021 dB of stock at both rates. The second channel receives
its normal feed here. This test is sensitive to the relative phase of
the two paths.

| High variant | Matched within 0.25 dB / 8,000 | Additional within 0.25 dB / 9,600 | Worst additional error |
|---|---:|---:|---:|
| Stock | 8,000 | 9,527 | 0.631 dB |
| Triangle | 8,000 | 9,540 | 0.680 dB |
| Triangle with lead | 8,000 | 9,528 | 0.631 dB |

## Cost and next decision

The [standalone timings](../reference/fold-timing.csv) compare High on
CPU 0 at 48 and 96 kHz with a 3,070 Hz sine and maximum drive. Test
1 and 5 V peak at full fold and 18 kHz cutoff, then 1 V at noon fold
and 379 Hz cutoff. Each process warms up for 200 ms of audio and reports
the median of 11 batches of that length. Alternate variant order across
six rounds per patch. With GCC optimization flags matching Rack, the
median of 36 paired time increases was 2.66% for triangular averaging
and 2.89% with lead. The latter's 10th and 90th percentiles were −1.30%
and +5.39%. These are two-channel engine timings. They exclude Rack
overhead, polyphony and changing controls.

The original sweeps cover steady controls. They do not establish
perceptual preference or hardware accuracy.

## Reproduction

Run `python3 blades/analysis/fold_alias.py` with the same setup as the
[gain audit](response-audit.md#reproduce), Linux taskset and g++.
The [runner](../analysis/fold_alias.py) builds temporary engine headers,
the [spectral and timing probe](fold_alias.cpp) and a headless module
from the Rack source. It writes three CSV files under `blades/.work`.
Run on an otherwise idle host for timing comparisons.
