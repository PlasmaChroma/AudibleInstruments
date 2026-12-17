# 12. Implementation order

| Step | Work | Evidence to proceed |
| --- | --- | --- |
| 1. Existing drive reference | Retain the three channel 1 variants | [Current regression commands](../spice/README.md) and independent knee tests pass |
| 2. V2164 | Build single-cell gain, loading, overload and bandwidth benches | Operating envelope, sensitivity plots and documented limits |
| 3. Single filter | Implement sheet 3 at forced control voltages | AC ratios and damping agree with ideal calculations, nonlinear onset and limiting converge |
| 4. Controls and mode | Add the frequency, resonance and morph networks | Tracking fit, CV sweeps, mode weights, phase and oscillation results |
| 5. Second channel | Audit sheets 2 and 4, add coupling | Channel symmetry tests and transposition matrix |
| 6. Complete circuit | Add sheet 5 routing and sheet 6 loads | Independent source and full patch tests, trim report and frozen references |
| 7. Standalone DSP | Fit the real-time engine, then optimize | Held-out residuals, stability, alias spectra and CPU report |
| 8. Rack | Integrate after scope approval | Host behavior, patch persistence and sample-rate tests |

The [playable Rack prototype](../tests/README.md) implements steps 7 and 8 provisionally using the circuit equations and the channel 1 drive reference. Steps 2 through 6 remain open for independent SPICE verification. Begin with the single-cell testbench. If manufacturer information cannot constrain overload or distortion, keep an explicit provisional model and bracket its consequences. Prioritize refinements that materially affect the results in [validation](11-validation.md). No step depends on access to a physical module.
