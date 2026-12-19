# Blades component and DSP comparison

Keep the current DSP. The two experiments can change the sound, but the
available measurements do not select either correction. All board numbers
below are simulations. No physical Blades was measured.

## 1. Drive current

[Sheet 5](../docs/blades_v40.pdf#page=5) puts 6.2 kΩ on IC4 MODE.
Assuming a 0.65 V MODE pin, this supplies 1.83 mA at +12 V, close to
1.91 mA for the 7.5 kΩ Class A fixture at +15 V. The 680 kΩ on IC16
gives only 16.7 µA. These are bias currents, not output limits.

[DC sweep](../reference/refine-overload.csv) at full drive with a ±5 V
input. Measure IC4D through a zero-volt sense source before IC2C. The
odd current is half the difference between positive and negative readings.

| Signal cell | Normal | +5 V drive CV | Folded 1 kHz fundamental, normal |
|---|---:|---:|---:|
| Nominal | 1.473 mA | 2.996 mA | 5.054 V RMS |
| Soft compression | 0.540 mA | 0.540 mA | 4.111 V RMS |
| Adjusted transistor core | 1.342 mA | 2.595 mA | 4.986 V RMS |

Only IC4D changes. The feedback Zeners hold IC2C near 5.7 V at the
nominal positive endpoint. Its summing input stays within 60 µV of ground.
This explains why the converter can pass substantially more current than
a linear 30 kΩ feedback resistor would allow before the amplifier rails.

The soft trial carries over the [Class AB fit](../spice/README.md#v2164-current-and-frequency-tests)
with the extended drive control range. The [transistor core](../spice/README.md#v2164-fixture-and-transistor-experiment)
uses the actual bias resistor but lacks a characterized current limit.
It also predicts an implausibly large offset near silence. Neither supplies
a reliable Class A knee. The soft trial's fundamental reduction is about
1.8 dB versus 0.12 dB for the core. A useful discriminating measurement
is IC2C voltage and feedback current with the 6.2 kΩ bias and actual Zeners.

## 2. Gain-dependent phase

[Isolated IC16 sweep](../reference/refine-phase.csv) includes the 510 Ω
and 560 pF input branch, 30 kΩ frequency input or 15 kΩ return, and
virtual-ground output. The transistor model uses 680 kΩ MODE bias.
At the same 10 kHz probe frequency, phase goes from −1.10° at the
100 Hz setting to −0.067° at 10 kHz. At the 18 kHz setting and probe,
the transistor model gives −0.133° in the frequency path and −0.240°
in the return. The earlier pole trial gives −2.23° and −5.14°.

The phase candidate changes only the damping slope. For the nominal
and transistor [onset tables](../reference/fixture-filter.csv) convert
threshold voltage V to return gain 2 exp(−3.488765 V). Difference the
two models at 100 Hz and 18 kHz, then divide the change by 17,900 Hz.
Subtract 2.16 × 10⁻⁷ times cutoff in Hz from damping. This preserves
the low-frequency intercept and tests the net onset trend. Other model
differences also affect onset, so this does not isolate intrinsic phase.

## 3. Temperature

[Tracking sweep](../reference/refine-thermal.csv) scales the exponential
coefficient by 300.15 / T in kelvin around the existing 27 °C reference.
Only that coefficient varies. All cells track perfectly, all other
components including diodes remain fixed. See [separate diode results](../reference/temperature.csv).

From 10 to 45 °C, normal full drive remains at 8.836 V/V, versus 10.07 to
7.81 V/V with IC4D control voltage frozen. The shared slope cancels through
the matched servo. The morph and MAIN cells also track to within 0.001%
at knob settings 0.75 and 0.65. Cancellation fails at the artificial
−0.9 V gain bound with +10 V patched CV. Those extrema depend on the
chosen bound. The voltage-driven cutoff is different. At default trim and
noon, ideal tuning goes from 590.2 to 597.5 Hz for 27 to 28 °C, about
21 cents. This is a sensitivity calculation, not a prediction of case
temperature, thermal gradients, trimmer calibration or warm-up time.

## 4. Variation

[Seed 2164](../reference/refine-spread.csv) generates 96 independent uniform
draws around the [parts list](../hardware_design/Blades.xlsx) plus nominal row
zero. Vary R11 by ±0.1%, and R131, R132, R110, R115, R122, R142, C62, C63,
R27, R41, R21, R32, R22 and R182 by ±1%. Hold active devices, references
and trims fixed. These are illustrative assumptions about independent
variation. The 5th to 95th percentile ranges are 15.377–15.766 kHz
for the BP crossing at nominal 18 kHz, 0.83815–0.84940 V for onset,
and 8.522–9.105 V/V for normal full drive. The transistor model's
6.2 mV onset shift is comparable to the one-sided passive spread.
Soft compression at full input is much larger than the drive gain spread.

## Candidate build and listening test

Run from blades with the [corrected Zener file](../spice/README.md#corrected-zener-comparison),
ngspice, Python with NumPy, and g++.

```sh
python3 analysis/refinement.py
python3 analysis/candidates.py
```

The [first runner](../analysis/refinement.py) produces five SPICE tables.
The [second](../analysis/candidates.py) compiles the current engine and
two temporary variants using the [standalone probe](refinement.cpp).
It writes the DSP table and drive-ab.wav under .work. For the recorded
timings the second command was pinned to CPU 7. The compression variant
precomputes the soft current curve in the drive lookup table and its
antiderivatives. The original clip table remains in the filter limiter.
The variant excludes the experimental bandwidth and slew terms. Neither
candidate changes Rack patches or the production plugin.

[SPICE tones](../reference/refine-tones.csv) report IN_1. Compare with
the drive columns of the [DSP results](../reference/refine-dsp.csv).
DSP drive is the last internal sample per host frame, before filtering.
The first three spectral columns are OUT 1. The 8 kHz LP and nonlinear
output stage can change the result considerably. All levels are RMS volts.

| Case | Excitation | Carrier and measured products |
|---|---|---|
| sine | 5 V peak, 1 kHz | 1, 2, 3 kHz |
| pair | 2.5 V peak each, 4 + 5 kHz | 4, 3, 6 kHz |
| mod | sine with 3 V drive CV ±2 V at 3 kHz | 1, 2, 4 kHz |
| offset | sine with the CV frequency at 2.5 kHz | 1, 1.5, 3.5 kHz |

Use the last 2 ms of 4 ms in SPICE, checking 0.1 and 0.2 µs maximum
steps, and the last 100 ms of 200 ms in DSP. At 3 kHz the products
overlap harmonic bins. The upper product for nominal drive at High
48 kHz is 0.130 V versus 0.038 V in SPICE. With 2.5 kHz modulation the
upper sideband is 0.180 versus 0.189 V. These tests show where the
static table cannot reproduce circuit dynamics. In the offset case,
soft compression lowers the OUT 1 upper sideband by 5.67 dB.
In the pair test it changes the 3 and 6 kHz products by +0.16 and
−0.40 dB. The listening file uses sine, pair, mod in order, stock then
soft for each, with one common scale, 20 ms fades and 250 ms gaps.
This is an audition aid, not a blinded audibility test.

At 18 kHz nominal tuning and a 0.840 V resonance port, the phase variant
starts oscillating in all six rate and quality combinations. Stock stays
silent. At 0.900 V and High 48 kHz the strongest bin changes from
16,200 to 16,210 Hz (10 Hz resolution) and span from 10.33 to 10.50 V.

| Mean single-thread engine time | Stock | Soft | Phase |
|---|---:|---:|---:|
| High | 4.45% | 4.46% | 4.48% |
| Balanced | 3.27% | 3.24% | 3.27% |
| Economy | 1.75% | 1.74% | 1.75% |

Each timing is the median of four alternating runs. Average over 48 and
96 kHz, the four tone cases, sustained oscillation and a two-channel CV
sweep. Exclude the onset case because silence and sustained oscillation
have different workloads. Timings include recording two signals and
exclude Rack host overhead. Differences this small do not establish a
speed advantage.

## Both IC4 cells with TI amplifiers

Run `python3 analysis/drive_ensemble.py` from blades with the
[TI setup](../spice/README.md#board-component-comparisons). The three
[fits](../reference/fixture-ambiguity.csv) vary collector capacitance
and transconductance together. They share the same bias, mirror and tail
assumptions. Each cell gets the bias inferred from the single 6.2 kΩ
MODE resistor. This approximation omits shared bias coupling and a
validated high-current limit. The nominal comparison uses exponential
cells throughout. All four use the TI amps, drive servo, corrected
Zeners and folder.

[Drive output](../reference/ensemble-tones.csv) at full drive and fold,
27 °C, using the four stimuli above. Compare RMS volts against the
48 kHz High stock drive columns. Deltas use the middle fit.

| Component | Rack | Nominal SPICE | Three transistor fits | Δ vs Rack |
|---|---:|---:|---:|---:|
| 1 kHz fundamental | 5.049 | 5.056 | 4.897–4.901 | −0.26 dB |
| Third harmonic | 1.093 | 1.113 | 0.929–0.933 | −1.38 dB |
| Pair, 4 kHz tone | 2.948 | 3.033 | 2.797–2.803 | −0.44 dB |
| Pair, 3 kHz product | 0.559 | 0.606 | 0.430–0.434 | −2.21 dB |
| Offset, 1.5 kHz sideband | 0.191 | 0.186 | 0.243 | +2.09 dB |
| Offset, 3.5 kHz sideband | 0.180 | 0.189 | 0.247–0.248 | +2.75 dB |

The middle fit shifts the normal servo voltage from −624 to −596 mV.
The fundamental falls another 0.086 V relative to the earlier IC4D-only
experiment, which also used different amplifiers. The soft hypothesis
(4.111 V) gives a much larger change. The offset case separates the
sidebands from harmonics. The synchronous mod case mixes both.

Start transients directly to avoid failed DC initialization. Seed the
0.2 pF core junctions at 45 °C. Measure the last 2 ms of 4 ms on a
0.5 µs grid. Halving maximum steps from 0.4 to 0.2 µs changed all nominal
temperature tone measurements by less than 0.2 mV at nominal MODE.
[Gate tests](../reference/ensemble-gate.csv) use half the difference
between ±0.2 V runs to reject offset at 43% drive, zero fold and a
−5 V CV pulse from 1 to 3 ms. Recovery to 1% takes 119 µs nominal
and 120.5–121 µs with the fits, within 0.5 µs across steps. Active
signal drops from 40.45 to 28.81 mV in the middle fit.

Changing MODE resistance by ±1% moves the middle fit's fundamental by
under 0.002 V. Sweeping the entire circuit from 10 to 45 °C moves it
from 3.34 to 6.38 V. Even the fixed-law nominal cells give 3.60 to
6.49 V. This is a sensitivity of the full folded circuit. The diode
temperature behavior has no board calibration.

The [independent checks](../reference/ensemble-bench.csv) weaken the
case for changing Rack. All three fits miss the two unclipped 2 kHz
scope gains by −0.68 to −0.87 dB. Nominal misses by −0.20 to −0.22 dB.
The fits also give about 0.0046% second-plus-third distortion in the
Class A unity fixture against a typical 0.02% target. Agreement across
the fits only establishes low sensitivity to this particular parameter
tradeoff. Neither check establishes real overload behavior on Blades.
