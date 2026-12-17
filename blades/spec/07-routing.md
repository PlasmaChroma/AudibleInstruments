# 7. Routing

Sheet 5 implements two different crossfades. Let x be RAW_IN_1, y1 and y2 the internal filter outputs, and p and q the signal gains of IC4B and IC5C. With trimmed unity inversion, ideal op-amps and negligible capacitive loading, IC9A/B, IC1A, IC8B and IC8D yield

```
IN_2_NORMALIZATION ≈ y1 + p (x − y1)
MAIN ≈ y2 + q (y1 − y2)
```

The signs follow the inverting stages. R197 || R72 and R140 || R79 are each 31 kΩ. With a 30 kΩ input resistor and an ideal voltage source, unity inversion predicts approximately 1 kΩ for R198 and R139. Test the trim across its range. R194 and the second input resistance affect the actual signal seen by drive 2.

| ROUTING | Unpatched input 2 | MAIN |
| --- | --- | --- |
| CCW | Check internal normal separately | y1 |
| Noon | Raw first input | Blend of y1 and y2 |
| CW | First filter output | y2 |

An inserted J16 disconnects the internal normal at every setting. J12 and J14 remain independent. Recover p and q from the separate IC4C and IC5B control loops with R128, J6 and R179. Do not assume identical slopes, equal power or exact equal weights at noon.

Drive the three source nodes individually, then with equal signals and opposite polarity. Sweep the knob and CV through both endpoints. Measure leakage, summed gain, phase and crossover continuity. Pay special attention to raw input bleed in series and cancellation with identical signals. Repeat with J16 patched to zero, a second sine and DC.
