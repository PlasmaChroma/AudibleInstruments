# Blades SPICE reference

This first baseline covers [sheet 1](../docs/blades_v40.pdf) from J10 to IN_1 at IC2A pin 1, before the filter. It includes J3 switching, the drive servo, VCA, feedback limiter, both diode folders and the response mixer. It excludes the indicator, jack protection, downstream load, filters, routing and second channel. Results are nominal simulations at 27 °C. No hardware measurements have been used.

![Drive transfer and detail around zero](../reference/drive.svg)

## Reproduce

Run from the blades directory with Python 3, NumPy and ngspice. Tested with NumPy 1.26.4 and ngspice 42. The script prefers a local executable under .work/ng/usr/bin and otherwise searches PATH. To recreate the local installation on Ubuntu 24.04, run `mkdir -p .work && (cd .work && apt-get download ngspice && dpkg-deb -x ngspice_*.deb ng)`. No system install is needed.

```sh
python3 analysis/drive.py
```

The runner creates temporary decks under .work, checks DC symmetry, normalization, mute, gain law, fold count, timestep convergence and the saved CSVs. To deliberately update the reference after a model change, run both commands below and review the differences.

```sh
python3 analysis/drive.py --write
python3 analysis/plot.py
```

The [standalone deck](testbenches/drive.cir) defaults to full drive and folding. Running it from blades with ngspice -n -b writes transfer.dat and waveform.dat in the current directory. The Python runner isolates those files.

## Test conditions

Each [reference](../reference/) sweep covers −5 to +5 V in 5 mV steps. Columns follow the input, J3 tip, IC2B control output, IC2C clipped signal, IC6B and IC6A outputs, then IC2A. The sine file contains the mixer outputs for a 1 kHz, 5 V peak sine starting at zero, sampled every 2 µs for 4 ms including the endpoint. For spectral comparisons use the last two cycles excluding the endpoint (rows 1000 through 1999, zero-based). Time is in seconds and signals are in volts.

| Case | R17 drive | R80 electrical fraction | J3 |
| --- | ---: | ---: | --- |
| minimum | 0 | 0 | open |
| near_unity | 0.43 | 0 | open |
| clip | 1 | 0 | open |
| blend | 1 | 0.1 | open |
| fold | 1 | 1 | open |
| patched_zero | 0 | 0 | 0 V |
| patched_2v | 0 | 0 | 2 V |

R80 is an audio taper with its wiper grounded. The fraction specifies the resistance from the lower terminal to ground divided by 10 kΩ. The blend setting is illustrative. Its mechanical position remains unknown. R17 includes wiper loading. Open J3 sees approximately 2.27 V from R182 and R22 with the servo in regulation. The [manual](../docs/manual.html) describes this as 2 V. The 43% test approximates 11 o’clock and gives 0.990 V/V near zero at IN_1. Full folding changes slope near +50 mV and +315 mV with mirrored turns below zero.

## Model assumptions and checks

- [Drive netlist](subcircuits/drive.lib) uses schematic designators and nominal values from the [parts list](../hardware_design/Blades.xlsx). Supplies are represented by fixed headroom and ideal ±5 V references.
- [V2164](../datasheets/v2164.pdf) uses virtual-ground current sensing, −33 mV/dB, 5 kΩ control loading and gain bounds of −100 to +20 dB except for the [drive signal cell](#scope-trace-check). The IC4A control divider includes that load. Changing the assumed loading from 4.5 to 5.5 kΩ changes full-drive IC4D gain from 9.59 to 8.26. This is a sensitivity experiment, not a specified tolerance. Current overload, bandwidth, noise, feedthrough and mismatch are unmodeled. Large-signal gain and clipping need bench validation.
- [OPA167x](../datasheets/opa167x.pdf) uses a single pole, 16 MHz gain bandwidth, approximate slew limiting and ideal output drive with ±11 V clipping. A 1 Ω shunt limits internal windup during saturation. See the [TI comparison](#board-component-comparisons) for negative DRIVE CV recovery.
- The [device models](models/analog.lib) use provisional diode parameters. The Zener knee at low current and the 1N4148 forward curves directly influence fold positions. Validate those against measurements before treating them as hardware targets.
- Reducing the maximum integration step from 50 to 25 ns changed the full-fold sine by at most 0.268 mV at the sampled points. This checks numerical stability for this stimulus only.

## Optional vendor Zener comparison

Download the [Diodes Incorporated BZT585B5V1TQ SPICE model](https://www.diodes.com/part/view/BZT585B5V1TQ) and place the original file at `blades/.work/vendor/BZT585B5V1TQ.spice.txt`. Keep its original line endings. The runner checks the SHA-256 of the 2018-04-13 revision. The model is excluded from Git and is unnecessary for the default tests.

From the repository root, run the following command with ngspice 42.

```sh
python3 blades/analysis/drive.py --vendor-zener
```

The runner substitutes the manufacturer's BZT585B5V1T subcircuit for D4 and D5 in a temporary deck. It retains the baseline 1N4148 and op-amp models. All seven cases run at full resolution. Every tenth sample is checked against [separate checkpoints](../reference/vendor-zener/) at 50 mV DC or 20 µs transient spacing. Adding `--write` in this mode updates only these checkpoints.

| Measurement | Default | Vendor Zener |
| --- | ---: | ---: |
| Small-signal gain at 43% drive (V/V) | 0.9898 | 0.9902 |
| IC2A output at +5 V input, maximum drive and fold (V) | 5.439 | 6.462 |

PSpice compatibility mode handles T_ABS. ngspice 42 reports that it ignores IBVL and TBV1 on both devices. The [PSpice diode reference](https://rincon-mora.gatech.edu/spice/pspice.pdf#page=133) identifies these as the low-level reverse breakdown knee current and linear breakdown voltage temperature coefficient. The knee affects the clipping region, and this run does not establish the error relative to PSpice or hardware. The test stops if the ignored parameter list changes so the numerical comparison can be reviewed.

## Corrected Zener comparison

Use this variant for nominal D4/D5 clipping estimates. It requires the same unmodified vendor file as the comparison above. Run from the repository root.

```sh
python3 blades/analysis/check_breakdown.py
python3 blades/analysis/drive.py --corrected-zener
```

The first command works without the vendor file. It checks the two reverse currents independently and together through 2.05 Ω at 111 voltages from 4.55 to 5.10 V at each of 17, 27, 37 and 47 °C. The second checks the entire drive circuit at 27 °C against [dedicated checkpoints](../reference/corrected-zener/). Append `--write` to the second command only to refresh those checkpoints.

The [adapter](../analysis/drive.py) reads the pinned DR2 model card into memory. It preserves the other two vendor branches and the DR2 forward diode. It moves DR2's series resistance outside the intrinsic junction, disables native breakdown on that diode and connects [two reverse current sources](models/breakdown.lib) across the junction. Both currents therefore see the same voltage after the series drop. The vendor file remains unchanged.

Following the [PSpice Reference Manual, pp. 133–135](https://rincon-mora.gatech.edu/spice/pspice.pdf#page=134), for positive reverse junction voltage V and temperature T in °C,

```text
BV(T) = BV × (1 + TBV1 × (T − 27))
VT = k × (T + 273.15) / q
Irev = IBV × exp((V − BV(T)) / (NBV × VT))
     + IBVL × exp((V − BV(T)) / (NBVL × VT))
```

NBVL defaults to 1. The model uses a linear continuation above an exponential argument of 12 to limit extreme solver trial values. The verified range stays below this threshold. The nominal temperature is fixed at 27 °C.

With the original generic folder diodes, the +5 V maximum drive and fold case gave 5.718 V with the breakdown correction and 6.462 V without it. The corrected deck now includes the fitted 1N4148WT devices below and gives 5.943 V. TBV1 contributes zero shift at nominal temperature. The reconstructed breakdown equations have been checked numerically. Native PSpice and hardware validation remain open, including temperature behavior of the rest of the circuit.

## Filter 1 at forced control voltages

Run `python3 blades/analysis/filter.py` from the repository root. Add `--corrected-zener` to include the local BZT585B5V1TQ comparison. This uses the vendor file described above. The [testbench](testbenches/filter.cir) and [sheet 3 core](subcircuits/filter.lib) stop at the three internal filter nodes. They exclude the panel controls, frequency calibration, drive, output mixer and channel 2.

The script chooses VCA control voltages for ideal frequencies of 100 Hz, 1 kHz, 10 kHz and 18 kHz. At each frequency it tests resonance cell gains of 0.04, 0.06, 0.15 and 0.5. It finds the zero crossing of the imaginary part of the inverse BP transfer. The real part there estimates damping. Interpolating the sign change in damping gives a local estimate of onset. The AC tests repeat at twice the frequency resolution. Unstable operating points are used only to linearize around zero.

At the nominal 1 kHz setting a 10 mV, 50 µs pulse tests both sides of the estimated onset. The script checks the envelope growth and decay signs and repeats with half the maximum timestep. For the corrected model the onset estimate is 0.85778 V on the resonance cell, with slopes of +31.02/s and −30.94/s at gains 0.005 below and above the crossing. This test ends before nonlinear settling.

### Results with ngspice 42 at 27 °C

BP zero-phase frequency in Hz at resonance cell gain 0.15, all controls fixed at the same voltages across columns.

| Ideal | Zero junction capacitance | Generic 80 pF per device | Vendor 200 pF per device |
| ---: | ---: | ---: | ---: |
| 100 | 100.00 | 99.96 | 99.90 |
| 1000 | 999.95 | 996.20 | 990.65 |
| 10000 | 9996.84 | 9640.23 | 9170.32 |
| 18000 | 17990.15 | 16882.12 | 15547.30 |

D21 and D24 connect BP to the input of IC16A. At zero bias their equal junction capacitances form a series pair. The first integrator sees an effective capacitance of approximately C62 + A × Cpair. The second keeps C63. For equal integrating capacitors C, the [ideal frequency](../spec/04-filter-core.md) therefore gains a factor of 1 / sqrt(1 + A × Cpair / C). The script checks all measured crossings against this prediction within 0.2%. The corrected variant also changes the diode conduction model. The generic versus zero-capacitance comparison isolates capacitance alone.

This demonstrates sensitivity to assumed zero-bias capacitance. The current DSP uses a memoryless limiter. Do not apply the measured shift as a fixed EQ or global tuning correction. First check bias and signal dependence, actual control loading, and sustained oscillation frequency.

## Board component comparisons

Run `python3 analysis/board.py` from blades with the corrected Zener file installed as above.
Add `--ti` to include Texas Instruments models. Extract OPA167x.LIB from
[SBOMAC3](https://www.ti.com/product/OPA1678) as `.work/vendor/OPA167x.lib`
and TL074.301 from [SLOJ068](https://www.ti.com/product/TL074) as
`.work/vendor/TL074.lib`, preserving line endings. The [runner](../analysis/board.py)
checks both hashes and loads the local ngspice code models for PSpice switches.
Results go to .work. The tracked tables below include the TI run.

### Drive recovery and CV bandwidth

The [amplifier comparison](../reference/board-amps.csv) uses ±12 V for TI and
±5 V references throughout. At 43% drive, no fold and 0.2 V DC input, gate
the patched CV from 0 to −5 V for 2 ms with 1 µs edges. Measure the last
excursion at IN_1 beyond 1% of the active-to-muted difference after release.
Gear integration with 0.5 and 0.25 µs maximum steps gives consistent results.

| Model | Recovery at IN_1 | Pitch CV −3 dB | Resonance CV −3 dB |
|---|---:|---:|---:|
| Original (baseline) | 721 µs | 23.95 kHz | 35.82 kHz |
| Bounded (current default) | 119 µs | 23.95 kHz | 35.82 kHz |
| TI | 119 µs | 23.82 kHz | 35.45 kHz |

The TI circuit predicts 21.1 mV of muted output offset. Its active-to-muted
change agrees with the simplified model within 0.1%. The comparison supports
limiting the pole voltage during overload. It does not establish physical offset
or recovery. The [full LP recovery test](../tests/modulation.md) measures a
different node and includes the filter settling time. Its unsuffixed cases
retain the old unbounded model for comparison.

The CV tests use the cutoff and resonance subcircuits at their default midpoint
settings. The TI run exercises IC2 and IC6 in the drive and IC19 in the CV paths.
The [TI filter sweep](../reference/board-ti.csv) uses all three IC14 sections
of the filter core. The DC solve sometimes produces NaNs with the vendor
models. Repeat the AC analysis with different gain brackets and optional
10¹³–10¹⁸ Ω shunts on ngspice nodes. Require two converged results within
2 ppm in frequency and threshold at each pitch. A failed solution never
enters the average or the reference. At nominal 18 kHz the TI threshold is
0.844825 V versus 0.843492 V with simplified amplifiers. This verifies the
small-signal comparison at forced controls. The [large-signal tests](../tests/large-signal.md) compare self-oscillation,
resonant response, saturation and recovery with the TI amplifiers. Supply
coupling and physical unit variation remain unverified.

### Filter sensitivity to VCA phase lag

The [sweep](../reference/board.csv) adds a single pole to the commanded
output current of each V2164 cell. Zero denotes the original instantaneous
model. The 500 kHz case uses the [datasheet](../datasheets/v2164.pdf)
unity-gain bandwidth as a sensitivity point. That specification includes a
10 pF feedback capacitor. Figure 17 varies with gain and does not establish
a common intrinsic pole. The 250 kHz and 1 MHz cases explore sensitivity.

At nominal 18 kHz the 500 kHz trial shifts the BP phase crossing from
15.551 to 15.578 kHz and the resonance control threshold from 0.8435 to
0.7091 V. At 1 kHz the threshold shifts from 0.8578 to 0.8467 V.
The runner solves for zero damping at the phase crossing, then checks
ringing growth and decay 3 mV either side at two timestep limits for all
six pitches in the 500 kHz trial. The default VCA remains instantaneous
pending independent phase measurements under the board's loading.

## Folder diodes

The [parts list](../hardware_design/Blades.xlsx) specifies Fairchild 1N4148WT.
The corrected drive replaces D14, D15, D17 and D11 with a
[fit](models/1n4148wt.lib) to the 25 °C curve in
[onsemi 1N914BWT/D, figure 1](https://www.onsemi.com/pdf/datasheet/1n914bwt-d.pdf).
Fit V − 0.65 Ω × I against ln(I) from 10 µA to 10 mA. The slope is
N × kT/q and the intercept is −slope × ln(IS). Approximate the capacitance
plot using 0.567 pF at zero bias, 1 V junction potential and grading
coefficient 0.075. Series resistance and transit time remain estimates.
The [ten readings](../reference/folder-diode.csv) are approximate training
points. The largest residual falls from 16.8 to 7.5 mV. Extrapolation below
10 µA is especially relevant to the first turn.

Run `python3 analysis/folder.py` to check the fit and [vary four resistors](../reference/folder-corners.csv)
individually by ±1%. With a 25 µV input grid the nominal turns are at
51.175 and 313.425 mV. The second ranges from 310.475 to 316.400 mV.
These are sensitivity cases, not production limits. Regenerate the shared
Rack table with `python3 analysis/drive_table.py`. The generic and vendor-only
checkpoints retain their historical diode models.

## V2164 current and frequency tests

Run `python3 analysis/vca.py` with the corrected Zener file installed.
The [trial subcircuit](models/vca-trial.lib) preserves the nominal gain
law and adds a slew-limited pole, low-level compression and a high-current
knee. Pin voltages and currents remain in V and A. Internal voltages use
1 V per mA. The [Coolaudio datasheet](../datasheets/v2164.pdf) gives
typical Class AB values at ±15 V and 25 °C. Treat 0 dBμ as 0.775 V RMS.
With 30 kΩ conversion and a 1 kHz sine the isolated trial gives 0.1602%
THD at 0 dBμ and 0.998% at +22 dBμ. The coefficients were selected to
match these two numbers. The script measures harmonics 2–20 and omits noise.
The datasheet uses harmonics 2–3 for nominal THD and THD+N for headroom.
A bipolar step checks the 0.7 mA/µs current slew limit.

The trial interpolates from 500 kHz at unity to 200 kHz at ±20 dB,
holding the latter below −20 dB. This crude reading of figure 17 omits
the notch and includes effects of the test fixture. The 30 kΩ and 10 pF
test load alone has a 531 kHz corner. Assigning all lag to the VCA may
therefore overstate phase loss in the [IC16 sweep](../reference/vca-filter.csv).

The [drive experiment](../reference/vca.csv) changes only IC4D and checks
two maximum timesteps. At maximum drive with a 5 V peak sine, the commanded
current reaches 1.47 mA. The trial reduces the folded fundamental from
5.05 to 4.11 V RMS. The board has ±12 V rails and MODE bias resistors.
Neither the actual overload knee under those conditions nor the balance of
even and odd harmonics follows from the two calibration targets. Rack and
the default reference retain the nominal VCA. A useful hardware check would
measure gain and phase through IC16 with its actual compensation network
and record IC2C at rising sine amplitudes before fitting the folder output.

## Independent V2164 evidence

Run `python3 analysis/evidence.py` with the corrected Zener file. The
[September 2022 Coolaudio bench](https://dad8893.blogspot.com/2022/09/v2164.html)
uses ±12 V, 6.8 kΩ MODE bias, 33 kΩ conversion resistors, 100 pF feedback
and a TL072. Its [four clipping observations](../reference/external-clipping.csv)
bracket the negative output swing around 11 V. Assuming an ideal current
converter up to that swing, the −33 mV/dB law continued to −0.9 V predicts
all four classifications. A +20 dB clamp predicts neither clipped case.
This tests the gain cap indirectly. The amplifier can clip first, and this
fixture has different bias from Blades. It cannot identify the VCA current limit.

The [IC4D sweep](../reference/drive-cv-limit.csv) changes only the lower control
bound from −0.66 V to −0.9 V. At maximum drive the first affected patched CV
on a 10 mV grid is +2.71 V. The unpatched normal is below that point. The
reported small-signal gains are at 1 kHz, clip mode, measured at IN_1.

[Coolaudio figures 13–14](../datasheets/v2164.pdf) show bandwidth varying
with feedback capacitance and a unity-gain response with 10 pF. For two
independent first-order sections, solve
(1 + (500 kHz / 530.516 kHz)²)(1 + (500 kHz / f)²) = 2.
This gives f = 2.055 MHz for all remaining lag combined under that assumption.
Figure 13 also shows bandwidth above 1 MHz at small capacitance. The
[filter sweep](../reference/fixture.csv) includes 1.5 MHz as an intermediate
sensitivity case. The gain dependence, actual phase and converter contribution
are unresolved. None of these fixed poles is a measured IC16 response.

### Scope trace check

The [original scope captures](https://dad8893.blogspot.com/2022/09/v2164.html)
provide a gain measurement independent of identifying the clipping threshold.
For the 1 Vpp sine at −0.8 V control the clean output spans about 16.6 Vpp
(+24.4 dB). At 0 V control the same nominal input gives a scope reading of
0.995 Vpp. The 2 Vpp sine at −0.6 V produces about 16.6 Vpp as well.

To reproduce [the trace estimates](../reference/scope.csv), save the four
640 × 406 PNGs under the clipping heading in article order (−800, −900,
−600, −700 mV) to `.work/vendor/scope/vscope0.png` through `vscope3.png`.
Run `python3 analysis/scope.py` with Pillow and NumPy. The script reads the
median cyan trace height in each column at 5 V per division, fits a 2 kHz
sine plus DC using only samples within ±9 V, and repeats within ±7 V.
The inferred amplitudes agree within 2% between windows. At −0.7 and −0.9 V
the fitted sine extrapolates through clipped peaks. Those two amplitudes
are estimates of demand, not measured output swings. All four fits fall
within 0.23 dB of the exponential law. The captures are from one fixture,
with a different MODE resistor from Blades. Pixel resolution, source
calibration and device spread limit the precision.

The nominal drive signal cell now follows the law down to −0.9 V, the
last tested control setting. The resulting +27.27 dB ceiling bounds
extrapolation and does not establish a physical saturation point.
IC4A, filter and mixer cells retain their original limits. Large-signal
compression remains uncertain. At full drive with +5 V patched CV the
1 kHz small-signal gain rises from 7.19 to 12.92 V/V in clip mode.
Unpatched operation stays below the old ceiling.

Run `python3 analysis/evidence.py` to compare [18 DC sweeps](../reference/drive-cv-dc.csv)
against the compiled waveshaper. Each spans ±5 V in 5 mV increments.
The peak error across clip and fold is 1.79 mV. The engine test checks
channel gain ratios as CV increases and decreases in all three quality
modes. The [paired Rack benchmark](../reference/cpu-drive-cv.csv) used
the mono suite in ABBA order on core 7. The mean across the six cases
was 4.75% before and 4.68% after, within timing variation. The table
size and interpolation algorithm are unchanged.

## V2164 fixture and transistor experiment

Run `python3 analysis/fixture.py` from blades with ngspice 42, NumPy and
the local Zener file described above. The [runner](../analysis/fixture.py)
writes eight fixture-*.csv tables to .work. The tables below are the checked
results. No additional vendor library or source images are needed.

### Measurement circuit

The section 4 schematic in the [Coolaudio datasheet](../datasheets/v2164.pdf)
uses 30 kΩ at input and feedback, 500 Ω in series with 560 pF at the input,
±15 V supplies with 100 nF bypass, and either open MODE or 7.5 kΩ to V+.
Use 100 pF feedback for the drawn circuit and 10 pF for the bandwidth test.
The [OP275 approximation](testbenches/converter.lib) uses a 9 MHz dominant
pole response and 22 V/µs slew limit from the
[OP275 datasheet](https://www.analog.com/media/en/technical-documentation/data-sheets/OP275.pdf).
DC gain of 100,000 is assumed. The nominal swing limit is ±13.5 V.
Output loading, supply coupling and noise are omitted. Ideal rails make
the bypass capacitors electrically inactive.

[AC results](../reference/fixture-ac.csv) at 25 °C, 0 dB and 10 pF
include the converter. Phase is relative to the inverting low-frequency
response. The printed phase curve in figure 14 has no separate degree scale
in the local PDF, so these phase predictions have no absolute phase check.

| Cell | −3 dB frequency | Phase at 20 kHz |
|---|---:|---:|
| Instantaneous | 528.7 kHz | −2.29° |
| Earlier 500 kHz trial | 330.9 kHz | −4.58° |
| Figure 23 divider | 517.0 kHz | −2.37° |
| Adjusted core | 499.2 kHz | −2.45° |

At 100 pF the adjusted result falls to 53.0 kHz. Adding a fixed 500 kHz
pole inside the VCA double counts much of the rolloff under these assumptions.
The 2.055 MHz estimate above assumes two independent poles. It cannot
identify the phase response of the cell inside an integrator.

### What the transistor experiment represents

The [core](models/ssm-core.lib) follows Q1–Q8 in figure 23 of the
[Analog Devices SSM2164](https://media.digikey.com/pdf/Data%20Sheets/Analog%20Devices%20PDFs/SSM2164.pdf#page=7).
It models the two NPN pairs, PNP mirrors and loaded control divider.
The input amplifier and bias circuitry are approximations. Complementary
tail currents have a difference proportional to input error voltage and
a constant product. Their quiescent sum is 30 µA plus MODE current, with
MODE held at 0.65 V. Mirror emitters are held at 1.4 V. Device matching,
collector capacitance, current gain and transconductance are assumptions.
The simplified SSM drawing does not establish Coolaudio die parameters.

The published 4.5 kΩ / 500 Ω divider predicts about 22.3 dB at −0.66 V.
For the adjusted case preserve 5 kΩ total, use a divider fraction of
0.08965 from the ideal bipolar gain law at 25 °C, and match the inner
base resistance to the divider's parallel resistance. With 1 pF collector
capacitance, use beta 407 for 0.16% Class AB distortion at unity and
0.05 S input transconductance for the 500 kHz target. The
[temperature sweep](../reference/fixture-thermal.csv) holds control voltage
fixed. It excludes Blades trim, servo and reference drift.

### Checks outside the fit

- [Distortion](../reference/fixture-thd.csv) uses a 1 kHz sine with
  0.775 V RMS at 0 dBu. At ±20 dB gain use −10 and +10 dBu respectively.
  Compare harmonics 2 and 3 against the electrical table. At unity Class A
  the prediction is 0.0046% versus 0.02% typical. At ±20 dB Class AB the
  prediction is about 0.19% versus 0.30%. The large simulated Class A
  offsets are another warning about the simplified mirrors and bias.
- [Headroom](../reference/fixture-swing.csv) at +22 dBu requires about
  13.80 V peak at unity. Moving the converter limit from ±13.5 to ±13.9 V
  changes adjusted-core distortion through harmonic 20 from 0.664% to
  0.211%. The ±13 and ±14.9 V cases are sensitivity tests. The datasheet's
  1% THD+N criterion cannot uniquely determine a VCA current knee here.
- [Independent comparison](../reference/fixture-scope.csv) reproduces the
  passive network, supply and MODE connection of the
  [Ryood bench](https://dad8893.blogspot.com/2022/09/v2164.html).
  A 3 MHz converter proxy replaces the TL072. The adjusted small-signal
  gain falls 0.68–0.80 dB below the inferred trace gains. The simpler
  exponential law is closer. The clipping comparison also depends on the
  proxy's swing. All sine runs compare 0.4 and 0.2 µs maximum steps.
- [A to Synth](https://atosynth.blogspot.com/2021/01/exponential-vca-v2164-and-cv-response.html)
  reports an audible threshold around 1.2 V control. This is a listening
  observation without a calibrated output level. The
  [Thomas Henry filter build](https://www.eddybergman.com/2024/12/2164VCF-VCA.html?m=1)
  allows multiple 2164 variants. Neither supplies a controlled Blades-like
  phase or current-limit measurement.

### Implications for Blades

Replace only the three IC16 cells in the corrected filter deck with the
adjusted core. Use ±12 V, 27 °C, the sheet 3 MODE resistance of 680 kΩ
and forced control voltages. Each cell receives the same bias estimate.
Shared-package coupling is omitted. The [filter sweep](../reference/fixture-filter.csv)
predicts 0.83730 V onset at nominal 18 kHz. The [pulse test](../reference/fixture-ring.csv)
checks envelope decay and growth 3 mV either side of onset with two timestep
limits. This verifies the numerical boundary for the model.

[Three separate fits](../reference/fixture-ambiguity.csv) vary collector
capacitance from 0.2 to 5 pF and solve for transconductance by bisection.
Each reproduces 500 kHz and 0.16% nominal Class AB distortion. Their 18 kHz
thresholds span 0.82615–0.83984 V. This is a model sensitivity range,
not a statistical confidence interval. The standard simplified reference
gives 0.84349 V. The earlier 500 kHz single-pole experiment gives 0.70907 V.
Keep the transistor experiment offline until measured complex gain or
IC16 onset under matching loading can discriminate between the fits.
