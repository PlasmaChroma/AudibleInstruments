# 8. Control voltages and calibration

## Panel contract

| Function | Channel 1 | Channel 2 | Requirement |
| --- | --- | --- | --- |
| Audio in | J10 | J16 | DC coupled, channel 2 has a switched normal |
| Drive CV | J3 | J9 | Disconnect bias on insertion |
| Frequency CV | J4 | J8 | Bipolar attenuverter |
| V/oct | J11 | J15 | Dedicated unattenuated tracking |
| Resonance CV | J5 | J7 | Bipolar attenuverter |
| Mode CV | J1 | J2 | Continuous response control |
| Individual out | J12 | J14 | Independent filter taps |

Shared routing CV uses J6 with its own attenuverter. J13 is MAIN. Model the conditioning circuits at audio rate. Signed controls must invert, null and pass modulation at their respective extremes and center. Check center offsets separately. R184 and R188 are DNP in the BOM. Leave those optional feedback paths open.

## Derived calibration strategy

One octave requires twice the integrator gain. The nominal port slope predicts ΔVc = −0.66 log10(2) ≈ −198.68 mV per positive volt. Verify at the VCA control pins under load, including both cells and the trimmer. Sweep R196 and R195 in their 0–2 kΩ range. Choose the setting minimizing cents error per volt in the unclipped middle range. Report achieved slope, intercept and saturation limits. Check the published 8 Hz to 18 kHz knob span separately.

Trace SW1, F_CV_1_PRE and IC20C/D for relative tuning. At neutral CV with coupling on, channel 2 at noon should follow channel 1. Above and below noon check the direction and constancy of transposition. Vary both V/oct inputs and both attenuverted frequency CVs individually to identify which signals propagate. Test saturation at the range limits.

Use the [routing cancellation test](07-routing.md) for R198 and R139. Record trim values, objective, residual and model revision. These are proposed virtual adjustments. No factory settings are known. Treat R80/R81 audio taper, knob travel and component tolerances as separate uncertainties. Avoid tuning several unknowns to the same manual example.

## Rack calibration decision

Use the published 8 Hz to 18 kHz knob range, logarithmic interpolation,
1 V/oct tracking and unison at noon in SHIFT with neutral modulation.
Apply the same frequency ceiling to both filters in either switch position.
This keeps channel 1's available range predictable when coupling changes.
Preserve the extra conditioning stage for coupled modulation. The
[PCB audit and switch experiment](../tests/calibration.md#switch-comparison)
document why the circuit reference retains the additional R62 loading.
