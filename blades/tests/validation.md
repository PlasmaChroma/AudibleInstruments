# Blades DSP validation

The [measurements](../reference/validation.csv) compare the DSP at `bda6eca` against nominal circuits at 27 °C. They also include software-only stress tests. No physical Blades measurements were available. The [proposed targets](../spec/11-validation.md) are engineering goals. Treat the circuit model, especially high-frequency behavior and pot calibration, as a source of uncertainty.

## Reproduce

Use Python 3, NumPy and g++ from the repository root. The full run also needs ngspice and the [local corrected Zener setup](../spice/README.md#corrected-zener-comparison). This run used Python 3.12.3, NumPy 1.26.4, g++ 13.3 and ngspice 42.

```sh
python3 blades/analysis/validate.py --dsp-only --strict
python3 blades/analysis/validate.py --jobs 5
```

The [runner](../analysis/validate.py) builds a [standalone probe](probe.cpp) against the production engine. Temporary circuits and ordinary results stay under `blades/.work/`. Use `--write` on a full run to refresh the tracked CSV. Solver failures, convergence assertions and invalid outputs stop the run. Add `--strict` to exit unsuccessfully after reporting any tolerance misses. A full strict run is currently expected to fail.

The error column gives DSP relative to reference, signed in the listed unit. Gain comparisons use magnitude ratios. Nulls report the signed coefficient difference in V/V. Rows marked `measure` have no pass threshold. For `nonharmonic` the two value columns are harmonic and residual RMS volts from the same DSP output. The final ratio is residual over harmonic energy in dB.

## What the tests cover

- **Drive** — Sweep ±450 mV both ways in 25 µV steps with maximum drive and fold and the normal CV. Require agreement within 100 µV output and four extrema. Compare their input locations with the compiled table. The table and bench share the same diode model.
- **Filter** — Compare the BP phase crossing and peak at 144 kHz internal rate with AC analysis at damping-cell gain 0.15. For oscillation, pulse the isolated core at full resonance. Check two settled 25-cycle windows and halve the SPICE maximum step from 1/96 to 1/192 of the nominal period. Require agreement within 0.028% in frequency and 0.2% in amplitude across steps. Reconstruct DSP intersample peaks with a 64-point Lanczos kernel. Use internal rates corresponding to 44.1, 48, 88.2, 96 and 192 kHz hosts. This measures BP before output resampling.
- **Controls** — [Pitch and resonance](../spice/subcircuits/control.lib) use nine knob positions and −1 to +1 V in 0.25 V steps with FM off and full positive resonance modulation. Assume two 5 kΩ frequency ports and calculate the trim for one octave per volt. Compare the implied ideal integrator frequency and worst resonance error per knob position with the software equations. Tracking compares a +1 V ratio below clipping, independently of the absolute knob calibration.
- **Mixers** — Inject each signal separately at 1 Hz into the [mode and routing circuits](../spice/subcircuits/mix.lib). Compare real coefficients against the software equations at nine pot positions, zero CV and nominal unity trims. TL074 stages share the simplified OPA model.
- **Patches** — Duplicate the first channel with forced 2 and 4 kHz tuning, 0.45 V resonance control, 43% drive and no folding. Compare MAIN with engine output at 48 kHz for single, parallel, series and parallel with IN 2 patched to silence. Test LP, BP and HP at 250 Hz and 1, 2, 4 and 8 kHz. Skip magnitudes below 0.01 V/V. Apply the 0.25 dB gain screen even in attenuated bands. Phase at 1 kHz and group delay estimated over 750–1250 Hz include resampling latency.
- **Transients** — For the three unpatched LP routes, drive 1 kHz at 0.1, 1 and 5 V peak. Measure AC RMS, mean and harmonics 2–20 relative to the fundamental over four periods after 6 ms in SPICE and 96 ms in DSP. Check RMS agreement within 0.2% at 0.5 and 0.25 µs maximum solver steps. Small bias and distortion estimates are sensitive to settling and numerical noise.
- **Stress** — Modulate a two-tone patch at audio rates and compare SHIFT with equivalent absolute tuning. Follow ±20 V overload with silence in series. Check the last 100 ms for residuals. These are software consistency checks.
- **Spectrum** — Feed a coherent 3070 Hz sine at 5 V peak through the 18 kHz low-pass at 20% resonance. Discard 100 ms and analyze 100 ms of MAIN up to 20 kHz excluding DC. Count energy outside integer harmonics as an alias indicator. This includes noise and misses aliases landing on harmonics.

## Findings and priorities

Of 274 rows, 93 pass, 87 miss a proposed target and 94 are diagnostic. Many rows probe the same underlying behavior. The counts depend on the sweep grid.

1. **Full folding produces substantial in-band artifacts.** At full drive and fold the residual ranges from −25.5 to −22.9 dB over the five host rates. With 43% drive and zero fold it stays below −99 dB. The two cases also differ in drive level. Full-fold residual drops to −40.2 and −47.6 dB at 384 and 768 kHz. These high-rate runs still differ substantially. Compare a bandlimited shaper and higher internal rates at matched drive before choosing a CPU tradeoff. All four DC turning points agree within 0.29%.
2. **Check mixer loading and trim assumptions before fitting the crossfades.** At noon the circuit predicts −0.131 V/V LP leakage and +1.804 V/V BP versus 0 and +1.935 in software. Mode misses 13/15 non-null checks, MAIN 5/16 and the IN 2 normal 7/12. Across patches 42/59 gains exceed the screen. The worst is +3.96 dB in series BP at 8 kHz. At 1 kHz the largest absolute phase and delay differences are 23° and 0.112 ms. LP sine RMS agrees within 0.172 dB. At 5 V peak the THD differences stay within 1 dB, while at 1 V the single-channel DSP produces much less distortion (−97 versus −67 dB).
3. **Separate tuning calibration from dynamic filter error.** The assumed loaded pot gives 590 Hz at noon versus 379 Hz in software. Confirm the calibration range before changing this mapping. All seven trimmed octave ratios agree within 0.03 cents. Three of nine resonance positions miss 1% of span, peaking at 1.44%. With controls forced, the natural frequency misses 1% at 10 and 18 kHz, while all four peak gains agree within 0.24 dB. Full-resonance BP pitch misses 5 cents at 1, 10 and 18 kHz across all five rates. At nominal 18 kHz the circuit settles near 16.20 kHz versus 18.00 kHz in DSP. All 20 peak-to-peak results agree within 1.1%. Test the limiter capacitance and op-amp assumptions across bias and frequency before applying a correction.
4. **Stability checks pass.** SHIFT equivalence and recovery meet 1 µV at every host rate. Remaining independent work includes a coupled SHIFT and FM control circuit, near-onset sweeps, component sensitivity, a converged high-rate spectral reference and held-out cases for any future tuning. Hardware accuracy remains unknown.
