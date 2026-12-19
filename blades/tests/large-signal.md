# Blades large-signal filter comparison

Keep the Rack filter unchanged. The existing DSP tracks TI's OPA167x
model closely in self-oscillation, heavy saturation and recovery. At low
levels the harmonic estimates differ more. These are simulations of
channel 1 at 27 °C. No physical Blades was measured.

Across both DSP rates, the largest OUT_1 RMS level difference was
0.021 dB (rounded up) across all nine sine tests. For inputs of 5 V
peak and above, THD differed by at most 0.057 dB. Pulse recovery
differed by at most 11.46 µs. These results support keeping the
existing saturation behavior and Rack port protection without adding
another limiter inside the filter or increasing per-sample cost.

## Scope

Apply voltage directly at IN_1 after the drive stage. This isolates the
filter and lets the overload tests reach levels the drive stage may
already have limited. Force frequency and resonance at the VCA pins.
Both analog versions use the same nominal V2164 law and corrected
BZT585B5V1T feedback networks. Compare the bounded one-pole amplifiers
with TI's macro-models on ideal ±12 V rails.

The [DSP probe](probe.cpp) runs the production Filter at 144 and 192 kHz,
the High internal rates at 48 and 96 kHz hosts. Measure before host
resampling, routing and port protection. Cable inputs, the drive circuit,
CV conditioning, shared power rails and MAIN are outside this comparison.
The high-level tests therefore do not establish a maximum Rack port voltage.

## Self-oscillation

Pulse the isolated core with 2 V for one tenth of a nominal period at a
1 V resonance setting. Measure BP over two consecutive 25-cycle windows
after startup using [the existing estimator](../analysis/validate.py).
The isolated analog circuit uses IC14A, B and D. The [oscillator table](../reference/large-osc.csv)
includes both step sizes and both DSP rates.

| Nominal Hz | TI Hz | DSP Hz at 144 kHz | TI BP Vpp | DSP BP Vpp at 144 kHz |
|---:|---:|---:|---:|---:|
| 440 | 438.43 | 438.50 | 8.198 | 8.198 |
| 1000 | 992.85 | 993.09 | 8.201 | 8.201 |
| 4000 | 3897.29 | 3899.48 | 8.218 | 8.212 |
| 10000 | 9403.14 | 9412.94 | 8.250 | 8.212 |
| 18000 | 16202.95 | 16227.94 | 8.289 | 8.192 |

Worst DSP differences against finer-step TI results were 2.67 cents and
1.18% in peak-to-peak voltage, within the [5 cent and 2% targets](../spec/11-validation.md).
Replacing the simplified amplifiers with TI moved the fine-step results
by at most 0.09 cents and 0.11% in amplitude. The frequency difference
is smaller than the shift from halving the timestep.

## Driven response and saturation

For [sine tests](../reference/large-tone.csv) and
[recovery](../reference/large-pulse.csv), add the mode circuit at LP,
including IC14C, the IC18 servos and the IC18A output stage with its
four Zeners. Approximate the internal routing loads with 31 kΩ and
62 kΩ to ground. Measure OUT_1 before the jack resistor and LP at the
integrator. The table shows a 1 kHz sine with a 2 kHz nominal cutoff
and 0.45 V resonance. THD is the RMS of harmonics 2–20 relative to
the fundamental, expressed in dB.

| Input V peak | TI OUT_1 V RMS | DSP V RMS at 144 kHz | TI THD | DSP THD |
|---:|---:|---:|---:|---:|
| 0.1 | 0.181 | 0.180 | −117.89 | −90.28 |
| 1 | 1.805 | 1.803 | −67.96 | −70.91 |
| 5 | 7.114 | 7.113 | −18.41 | −18.40 |
| 8 | 8.125 | 8.122 | −14.72 | −14.74 |
| 10 | 8.313 | 8.294 | −13.95 | −13.98 |
| 12 | 8.370 | 8.354 | −13.63 | −13.64 |

At 10 V peak, the TI integrator spans 22.27 V while DSP spans 22 V.
The output feedback reduces the level discrepancy from 0.11 dB at LP
to 0.02 dB at OUT_1. At 12 V peak the TI output spans 19.46 V.
A second test puts the same sine at the 1 kHz tuning with 0.60 V
resonance. At 5 V peak the TI and 144 kHz DSP outputs are 6.586
and 6.584 V RMS, with THD of −24.22 and −24.27 dB.

At 2 kHz tuning, extending the simulation from 8 to 16 ms reduced
TI's measured harmonic voltage from 0.965 to 0.722 mV RMS for a 1 V
peak input and from 1.51 to 0.23 µV RMS for a 0.1 V peak input.
The corresponding DSP values at 16 ms were 0.513 mV and 5.53 µV RMS.
Stable output RMS alone does not establish that harmonics have settled.
These small readings are sensitive to settling and numerical error.
The nominal VCA also omits intrinsic distortion and noise.
The sweeps do not support adding a runtime distortion correction.

## Recovery

Step from zero to positive at 1 ms, reverse polarity at 2 ms and
release at 3 ms with 1 µs edges. Use 2 kHz tuning and 0.45 V resonance.
Subtract the final 0.5 ms mean. Measure the last excursion beyond
1% of the absolute peak, timed from the start of release.

| Pulse amplitude | TI OUT_1 peak | TI settling | DSP at 144 kHz | DSP at 192 kHz |
|---:|---:|---:|---:|---:|
| ±5 V | 9.284 V | 2337.5 µs | 2347.2 µs | 2349.0 µs |
| ±10 V | 9.730 V | 2421.8 µs | 2430.6 µs | 2427.1 µs |
| ±12 V | 9.730 V | 2453.8 µs | 2458.3 µs | 2458.3 µs |

The maximum timing difference is about two internal sample intervals.
At ±12 V the bounded SPICE amplifier takes 81.5 µs longer than TI.
The production DSP is closer in that case. Do not transfer that entire
difference to the software model.

## Reproduce

From blades with the [local vendor setup](../spice/README.md#board-component-comparisons),
ngspice 42, Python with NumPy and g++, run
`python3 analysis/large_signal.py`. The [runner](../analysis/large_signal.py)
writes three CSVs under .work. Reference engine revision is `644db52`.

- Gear integration, 160 nominal oscillator periods, maximum steps of
  1/192 and 1/384 period. Require pitch and span to agree within 0.028%.
- Driven cases use 0.5 and 0.25 µs maximum steps. Measure the final
  three cycles of each tone. At 2 kHz tuning, run for 16 ms at 0.1 and
  1 V peak and 8 ms otherwise. At 1 kHz tuning, run for 32 ms at 0.1 V
  peak and 20 ms otherwise. Reject RMS drift above 0.02% between first
  and last measured cycles. Require agreement within 0.2% for levels and spans, 2 µs for
  recovery and 0.5% plus 1 µV for total harmonic voltage.
- Initial TI overload trials with tighter solver tolerances stopped with
  timestep errors. The reference uses relative tolerance 0.00001 for
  oscillators, 0.001 for driven cases and 0.002 for TI at 10 and 12 V.
  Driven cases use 1 nA and 10 µV absolute tolerances. Repeat the four
  highest TI input cases at the fine step with relative tolerance 0.003
  and the same agreement checks. This tests sensitivity over a limited
  range. The script rejects aborted runs. No vendor model edits are used.
