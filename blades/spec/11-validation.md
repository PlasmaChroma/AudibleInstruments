# 11. Validation and proposed tolerances

## Independent checks

1. Audit each netlist against the schematic, BOM and board. Record omitted parts, substituted models, internal node names, fitted options and pin polarity.
2. Compare with the derived small-signal equations under their ideal assumptions. Check DC bias and current conservation. Restore device effects one at a time and explain deviations.
3. Verify convergence with smaller timesteps, tighter solver tolerances and opposite sweep directions. Preserve failure logs. A reference is usable when numerical changes are small compared with the proposed DSP tolerance. Use one tenth of that tolerance as an initial budget.
4. Freeze reference data before DSP fitting. Reserve interleaved knob and CV positions, input amplitudes and frequencies as unseen validation cases. Compare DSP at identical voltages, control positions, startup conditions and loads.
5. Compare complete patches against documented behavior. If the model contradicts the manual, document the discrepancy and test wiring, calibration and loading before changing DSP.

## Proposed DSP targets against converged nominal simulations

| Metric | Initial bound | Measurement |
| --- | --- | --- |
| Natural frequency | 1% relative | Fit complex small-signal BP response below oscillation |
| Passband and routing gain | 0.25 dB absolute | Compare non-null magnitude at identical frequencies |
| Resonant peak | 0.5 dB absolute | Refine frequency grid around the maximum |
| Oscillation pitch | 5 cents | Absolute 1200 log2 of frequency ratio after settling |
| Oscillation amplitude | 2% relative | Peak-to-peak over at least 20 settled cycles |
| Folding turns | 1% of reference input magnitude | Refine each extremum locally, both polarities |
| Control response | 1% of measured span | Compare normalized changes away from saturation |

These targets do not specify analog manufacturing accuracy. The existing 5 mV DC spacing cannot resolve a 1% shift of a 50 mV fold. Refine there to 50 µV or finer. Use absolute voltage error at zero crossings and leakage in dB relative to a driven endpoint at nulls. Report phase, group delay, DC bias, onset, recovery and alias energy even before limits are selected. Record any untested or failed target explicitly.

## Stimuli and reporting

- Sweep DC and sine amplitudes including 0, 0.1, 1 and 5 V peak. Include impulse, step, logarithmic sweep, two-tone, silence, overload recovery and audio-rate modulation. Compare internal and external taps.
- Exercise endpoints and intermediate settings, all routing normals, independent and coupled modes, series folding and both oscillators running. Include near-threshold cases on both sides of onset.
- Test 44.1, 48, 88.2, 96 and 192 kHz. Limit spectral comparisons to the common usable band. Align known resampling delay without fitting away phase error. Compare against a low-pass filtered, resampled high-rate reference. Increase the reference rate until residual alias estimates converge.
- Record revision, tool versions, model hashes, temperature, biases, trims, seed, stimulus, solver settings, units, settling interval, worst residual and failing case. Reject nonfinite states and solver failures.
- Vary documented component tolerances separately from hypothetical sensitivity ranges. Treat matched cells and common references as correlated where justified. Report numerical, DSP and device uncertainty separately. Simulated spread is not a measured population distribution.
