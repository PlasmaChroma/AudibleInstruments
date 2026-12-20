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

## Investigation status

The table above records the original plan. The [Rack implementation](../tests/README.md)
and circuit investigations have progressed in parallel. No physical Blades has been measured.

| Area | Current evidence | Remaining work |
| --- | --- | --- |
| Drive and V2164 | [Component fits and overload trials](../tests/refinement.md) | Keep nominal gain and phase. Class A saturation and intrinsic phase remain provisional. |
| Filter | [Converged reference and TI small-signal checks](../spice/README.md#board-component-comparisons) | [TI large-signal comparison](../tests/large-signal.md) supports the current filter. Check low-level harmonics against hardware when available. The nominal V2164 model omits intrinsic distortion. |
| Cutoff and SHIFT | [PCB and trim sweep](../tests/calibration.md) | Resolved for Rack. Keep the published range and noon unison. |
| Second channel | [Matched PCB subgraphs and unequal upper limits](../tests/calibration.md#3-channel-comparison-and-the-upper-cv-limit) | Resolved for Rack. Keep symmetric limits. The [switch comparison](../tests/calibration.md#switch-comparison) isolates the extra range in the circuit model. |
| Routing and loads | [Trim sweeps](../tests/calibration.md#4-routing-trim) support 1 kΩ on both paths. | Keep unloaded Rack gain. [Finite loads](../tests/response-audit.md#jack-loads) mainly attenuate the receiving jack. |
| Power and references | Use fixed ±12 V rails and ±5 V references. Retain amplifier headroom and clipping limits. | Defer supply sag, ripple, reference drift and coupling through shared rails. Revisit if measurements link them to a musically important discrepancy. |
| DSP and Rack | [Regression](../tests/validation.md), [extended audit](../tests/rack-audit.md) and [CPU](../tests/performance.md) | [Triangular averaging](../tests/fold-alias.md) is active in all modes. High passes 9,528 of 9,600 additional gain checks. Economy still has the largest errors. |
