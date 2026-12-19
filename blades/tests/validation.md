# Blades DSP validation

The [measurements](../reference/validation.csv) compare the DSP with the updated folder curve and routing delay against nominal circuits at 27 °C. They also include software-only stress tests. No physical Blades measurements were available. The [proposed targets](../spec/11-validation.md) are engineering goals. Treat the circuit model, especially high-frequency behavior and pot calibration, as a source of uncertainty.

## Reproduce

Use Python 3, NumPy and g++ from the repository root. The full run also needs ngspice and the [local corrected Zener setup](../spice/README.md#corrected-zener-comparison). This run used Python 3.12.3, NumPy 1.26.4, g++ 13.3 and ngspice 42.

```sh
python3 blades/analysis/validate.py --dsp-only --strict
python3 blades/analysis/validate.py --jobs 5
```

The [runner](../analysis/validate.py) builds a [standalone probe](probe.cpp) against the production engine. Temporary circuits and ordinary results stay under `blades/.work/`. Use `--write` on a full run to refresh the tracked CSV. Solver failures, convergence assertions and invalid outputs stop the run. Add `--strict` to exit unsuccessfully after reporting any tolerance misses. Diagnostic rows never cause a tolerance failure.

The error column gives DSP relative to reference, signed in the listed unit. Gain comparisons use magnitude ratios. Nulls report the signed coefficient difference in V/V. Rows marked `measure` have no pass threshold. For `nonharmonic` the two value columns are harmonic and residual RMS volts from the same DSP output. The final ratio is residual over harmonic energy in dB.

## What the tests cover

- **Drive** — Sweep ±450 mV both ways in 25 µV steps with maximum drive and fold and the normal CV. Require agreement within 100 µV output and four extrema. Compare their input locations with the compiled table. The table and bench share the same diode model.
- **Filter** — Compare the BP phase crossing and peak at 144 kHz internal rate with AC analysis at damping-cell gain 0.15. For oscillation, pulse the isolated core at full resonance at 100, 440, 880, 1000, 5500, 10000, 14000 and 18000 Hz. Check two settled 25-cycle windows and halve the SPICE maximum step from 1/96 to 1/192 of the nominal period. Require agreement within 0.028% in frequency and 0.2% in amplitude across steps. Reconstruct DSP intersample peaks with a 64-point Lanczos kernel. Use internal rates corresponding to 44.1, 48, 88.2, 96 and 192 kHz hosts. This measures BP before output resampling.
- **Controls** — [Pitch and resonance](../spice/subcircuits/control.lib) use nine knob positions and −1 to +1 V in 0.25 V steps with FM off and full positive resonance modulation. Assume two 5 kΩ frequency ports and calculate the trim for one octave per volt. Compare the implied ideal integrator frequency and worst resonance error per knob position with the software equations. Tracking compares a +1 V ratio below clipping, independently of the absolute knob calibration.
- **Mixers** — Inject each signal separately at 1 Hz into the [mode and routing circuits](../spice/subcircuits/mix.lib). Compare real coefficients against the compiled control functions at nine pot positions, zero CV and nominal unity trims. TL074 stages share the simplified OPA model.
- **Patches** — Duplicate the first channel with forced 2 and 4 kHz tuning, 0.45 V resonance control, 43% drive and no folding. Compare MAIN with engine output at all five host rates for single, parallel, series and parallel with IN 2 patched to silence. Test LP, BP and HP at 250 and 750 Hz and 1, 2, 3, 4, 6, 8 and 10 kHz. Skip magnitudes below 0.01 V/V. Apply the 0.25 dB gain screen even in attenuated bands. Phase at 1 kHz and group delay estimated over 750–1250 Hz include resampling latency.
- **Transients** — For the three unpatched LP routes, drive 1 kHz at 0.1, 1 and 5 V peak. Measure AC RMS, mean and harmonics 2–20 relative to the fundamental over four periods after 6 ms in SPICE and 96 ms in DSP. Check RMS agreement within 0.2% at 0.5 and 0.25 µs maximum solver steps. Small bias and distortion estimates are sensitive to settling and numerical noise.
- **Stress** — Modulate a two-tone patch at audio rates and compare SHIFT with absolute tuning after accounting for the 383 Hz term passing through R147/C90. Discard 100 ms for startup. Follow ±20 V overload with silence in series. Check the last 100 ms for residuals. These are software consistency checks.
- **Spectrum** — Feed a coherent 3070 Hz sine at 5 V peak through the 18 kHz low-pass at 20% resonance. Discard 100 ms and analyze 100 ms of MAIN up to 20 kHz excluding DC. Count energy outside integer harmonics as an alias indicator. This includes noise and misses aliases landing on harmonics.

## Changes from the first checkpoint

The original implementation at `bda6eca` and its validation checkpoint at `9ab304e` supplied the starting measurements. Retrieve the original table with `git show 9ab304e:blades/reference/validation.csv`. The new sweep covers more frequencies and rates. Compare matching cases across revisions.

- **Wavefolding** — First-order antiderivative antialiasing integrates the existing linear segments exactly, including sign changes and the flat ends. Near repeated samples use the midpoint to avoid cancellation. This adds half an internal sample of delay in the linear regime. The smoother matches the low-frequency magnitude curvature of the 3.54 and 3.60 µs poles after accounting for the averaging step.
- **Control loading** — R127 drives two 100 kΩ loads and R14 drives one. The routing pot sees R29 and the R28 offset. Apply CV separately from pot loading. Noon can leave some LP in the morph output and some channel 1 output in the second input. The mixer and resonance tests now use the same C++ helpers as Rack. The tuning control still uses the published 8 Hz to 18 kHz span.
- **Filter charge** — For BP voltage b the stored state includes a term proportional to 2πf × 30 kΩ × 100 pF × b/(1 + 0.14 |b|). Two nominal 200 pF junctions give 100 pF at zero bias. The 0.14 per volt rolloff and 0.68 large-signal prewarp factor approximate the simulated amplitude dependence. Both are modeling choices. The state adjusts when f changes to preserve voltage. BP measurements use the solved voltage directly. The LP tap corrects the extra trapezoidal integrator with a second difference scaled by −1/12 outside the feedback loop.
- **Output** — The implicit limiter includes R153 and 68 pF from C86 and the four series junctions at zero bias. This is a fixed-capacitance approximation. The drive table still supplies the static diode current.

## Results and limitations

The strict run passed all 698 checks with limits. Another 188 rows are diagnostic. This includes tuning and evaluation on some of the same cases. The additional 6 kHz test helped refine the LP correction, so the expanded grid is now a regression suite.

| Test | Worst measured discrepancy |
| --- | --- |
| 535 patch gains over five host rates | 0.2278 dB at 6 kHz in series HP at 96 kHz |
| 40 BP oscillator pitches | 2.83 cents against the simulated oscillator |
| 40 BP peak-to-peak amplitudes | 1.65% |
| Natural frequency and resonant peak | 0.128% and 0.263 dB |
| Mode, MAIN and IN 2 normal coefficients | 0.121, 0.007 and 0.047 dB |
| Resonance CV | 0.013% of span |
| Fold turning points | 0.196% |
| LP sine AC RMS | 0.041 dB |

- The worst full-fold nonharmonic ratio fell from −22.88 to −51.96 dB. The 384 and 768 kHz runs still differ by about 14 dB. A converged spectral reference and more signal levels are needed to isolate aliasing.
- The maximum 1 kHz phase and delay differences are 26.6° and 74.4 µs including resampling. THD remains sensitive to amplitude. At 1 V peak in parallel the circuit gives −63.94 dB and DSP gives −79.59 dB. The largest THD difference is 31.85 dB at 0.1 V in single mode where the reference is below −120 dB.
- Pitch comparisons use matched control voltages. At nominal 440 and 880 Hz, the reference oscillates at 438.42 and 874.36 Hz and DSP at 438.50 and 874.58 Hz. The trimmed voltage ratio by itself does not guarantee concert tuning. The assumed loaded frequency pot gives 590 Hz at noon versus 379 Hz from the published range. The largest knob mapping difference is 37.1%.
- See the [modulation report](modulation.md) for SHIFT and FM conditioning, component sensitivity and finite-depth control comparisons. No listening or physical hardware comparison is included.

## CV dynamics and oscillation onset

Run `python3 blades/analysis/dynamics.py` from the repository root with the same ngspice and corrected Zener setup. Results go to `blades/.work/` by default. Use `--write` to refresh both tracked tables. This additional bench examines the analog model independently of the DSP regression tests.

### Control response

The [CV sweep](../reference/cv-response.csv) linearizes the control circuits around 0 V external modulation at five physical knob positions. The drive jack is patched, replacing its normal bias. Resonance and routing attenuverters are fully positive. Pitch uses the dedicated V/oct input with nominal octave trim. Mode uses the active servo on each side of the transition. The IN 2 normal is omitted when its servo is saturated below noon.

The signed port slope describes control voltage per input volt at 1 Hz. Magnitude and phase are relative to that complex slope at each position. The corner is the first −3.01 dB crossing on a 100-point-per-decade sweep. Measurements are at the VCA controls, before the audio path and host resampling.

| Path | Corner range | Phase at 5 kHz with knob at noon |
| --- | --- | --- |
| V/oct | 23.9–24.0 kHz | −11.8° |
| Resonance | 35.7–35.9 kHz | −8.0° |
| Drive | 7.9–57.7 kHz | −8.9° |
| Mode | 13.8–57.1 kHz | −5.1° |
| MAIN routing | 5.9–7.2 kHz | −39.4° |
| IN 2 normal | 5.9–7.1 kHz | −39.6° |

R16 and C14 alone predict a 7.23 kHz pole. The servo adds further phase lag that depends on its operating point. At noon the modeled MAIN path attenuates 5 kHz CV by 1.73 dB. The earlier engine applied the routing equation immediately at each host frame. The current implementation models both stages. Linearized bandwidth alone cannot predict a sweep through servo saturation. The simplified op-amp and VCA models also limit bandwidth accuracy.

### Onset and model sensitivity

The [onset sweep](../reference/onset.csv) locates zero damping from the real part of inverse BP transfer at its phase crossing, interpolating between resonance cell gains 0.04 and 0.06. Doubling the AC grid from 301 to 601 points checks the extracted threshold. The knob columns use the loaded R14 equation at zero external CV. The previous DSP damping equation predicted a fixed 86.85% threshold.

At each of six cutoff settings, a 2 mV pulse excites the circuit with the resonance port 3 mV below and above the predicted boundary. Fit log positive peak voltage against nominal cycle count after discarding five cycles. The negative and positive slopes confirm decay and growth respectively. Halving the maximum step from 1/96 to 1/192 of a nominal cycle changes each slope by less than 1%.

At 18 kHz the nominal onset is 0.8435 V (85.40% knob). Halving or doubling the modeled op-amp gain-bandwidth product by changing its pole capacitor in a temporary AC deck moves onset to 0.8290 or 0.8510 V. These hypothetical changes test model dependence. They do not describe a device tolerance distribution. At 100 Hz the corresponding range is only 0.85851–0.85864 V. The new [damping approximation](modulation.md#oscillation-onset) targets the nominal bandwidth.
