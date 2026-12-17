# 5. Resonance and self-oscillation

## Derived onset

From the [linearized core](04-filter-core.md), damping is proportional to 2G − 0.1. In the stable region Q = 1 / (2G − 0.1). The ideal poles reach the imaginary axis at G = 0.05, corresponding to approximately +0.859 V on a nominal −33 mV/dB port. This predicts a control voltage inside the circuit. Knob position depends on the preceding network.

Sheet 3 uses IC16B with R142, J5, R178, R14 and IC19C/D. Sheet 4 uses IC17C with R141, J7, R180, R15 and IC20B/A. Verify the return sign by stepping G around the predicted crossing. Include the antiposed Zeners across the first integrator (D21/D24 and D22/D23). They limit growth through the feedback path. Clamping only the final output cannot reproduce this mechanism.

## Tests

At low, mid and high cutoff, excite a silent circuit with a small recorded pulse. Fit the slope of log peak amplitude after the pulse and before limiting. Bracket the zero crossing by bisection. Repeat in both sweep directions with smaller pulses. Distinguish decay, sustained oscillation and numerical growth by halving timestep and examining several hundred cycles where necessary.

Above onset measure settled frequency, peak-to-peak voltage, DC bias and harmonic ratios. Change mode during oscillation and measure phase. Below onset check ring-down and silence. For DSP, use a repeatable seed for tests and document the startup mechanism. Avoid injecting an audible signal to force oscillation.
