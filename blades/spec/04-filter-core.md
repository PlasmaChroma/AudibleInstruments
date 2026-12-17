# 4. Filter equations

Sheets 3 and 4 use a two-integrator state-variable filter. For channel 1 inspect IC14B, IC16A/D and IC14A/D. The integrating paths use R132/R131 = 30 kΩ and C62/C63 = 220 pF. Their nominal RC is 6.60 µs. Check IC17D/A, R126/R129 and C65/C64 on channel 2.

## Derived small-signal prediction

Let x = IN_1 and h, b, l denote HP_1, BP_1 and LP_1. Assume matched frequency cells of gain A, resonance cell gain G, ideal op-amps, open limiter diodes and negligible parasitics. R114, R115 and R110 are equal. R122 contributes 30/300 of the band-pass voltage. R142 injects the band-pass return through 15 kΩ.

```
w = A / RC
h = −x − l − 0.1 b
db/dt = −w (h + 2 G b)
dl/dt = −w b
D(s) = s² + w (2 G − 0.1) s + w²
b/x = w s / D(s)
l/x = −w² / D(s)
h/x = −s (s + 2 G w) / D(s)
```

The HP summing node includes a band-pass contribution. Preserve its actual phase for morphing. At unity A the ideal natural frequency is 24.11 kHz. This is a component scale, distinct from the manual's 18 kHz upper knob setting.

## Verification

Transcribe the summing networks, control loads, compensation components and feedback limiters. First hold control gains fixed. Sweep AC at multiple A and G below oscillation. Check low-frequency inversion at LP, high-frequency inversion at HP, BP phase, natural frequency and damping. Compare complex node ratios with the equations before enabling finite bandwidth and nonlinearities. Then connect the control circuits. Investigate residuals by changing one assumption at a time.
