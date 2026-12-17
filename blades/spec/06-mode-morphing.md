# 6. Mode morphing

## Circuit and derived weights

On sheet 3, IC14C forms an inverted sum of b and l through R118/R111 and R116. R104 converts it back to current. IC12A scales the sum of b and h through R98/R96. IC12B scales their combination. R173 feeds l directly to IC18A. The corresponding channel 2 devices include IC15B, IC13D/C and IC21D.

Ignoring clipping, C86 and port errors, let a and c be the current gains of IC12A and IC12B. Equal 62 kΩ summing resistors and R153 = 120 kΩ give

```
OUT_1 ≈ −(120/62) [l + c (a (b + h) − (b + l))]
      = −(120/62) [(1−c) l + c (a−1) b + ca h]
```

Check these limiting cases by forcing gains before connecting the mode control.

| a | c | Expected output divided by 120/62 |
| --- | --- | --- |
| any | 0 | −l |
| 0 | 1 | +b |
| 1 | 1 | −h |

The middle polarity matters for intermediate responses. Restore the control network, the four output limiter diodes and the jack resistor. Determine actual weights from node currents. Preserve residual leakage and headroom where supported by simulation.

## Tests

Sweep the mode pot and CV separately and together. Compare magnitude and unwrapped phase across the usable band. Verify the documented shelving responses between endpoints and phase modulation of a self-oscillating sine. Include an audio-rate mode sweep. Use coherent measurement windows and exclude phase checks at deep nulls.
