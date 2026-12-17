# 9. Real-time DSP architecture

## Proposed interface

Build a standalone C++ engine under blades/ before Rack integration. Accept sample rate, reset, normalized knob positions, switch state, voltages and connection flags. Return three voltages and two drive indicator levels. Expose internal nodes to offline tests. Keep separate integrator, control and oversampling state per voice and channel. Avoid allocation, file access, locks and SPICE execution in the audio callback.

## Model selection

| Existing implementation | Reuse candidate | Blades-specific work |
| --- | --- | --- |
| [Shelves SVFilter](../../src/Shelves/shelves.hpp) | Two-integrator state and RK2 comparison | Derive the HP summing node, damping and nonlinear BP limiter from sheets 3–4 |
| [Ripples V2](../../src/Ripples/ripples_v2.hpp) | Control filtering, startup, oversampling | Replace its cascaded cells and OTA feedback equations |
| [Ripples TPT](../../src/Ripples/tpt.hpp) | Implicit feedback solve and SIMD layout | Derive a new residual and Jacobian for the Blades loop |
| [Streams](../../src/Streams/analog_engine.hpp) | Gain conversion and current accounting | Fit the actual control loading and operating range |
| [Shelves filter generator](../../src/Shelves/aafilter.py) | Anti-alias filter design workflow | Choose rates and bandwidth from measured alias error |

Start with double precision and an independent high-rate solver. Compare explicit integration against an implicit trapezoidal implementation near oscillation. Measure pitch shift from discretization. Keep nonlinear feedback inside the integration step. Bound iterations and define a finite fallback on nonconvergence. Count fallback events in tests.

Characterize static drive curves and dynamic residuals before choosing lookup tables or equations. Preserve signed voltages and control history. Process the entire series path at the chosen internal rate to avoid aliasing between nonlinear stages. Compare 2×, 4×, 8× and higher as needed. Select the lowest rate meeting the spectral and stability tests. Recheck after SIMD and float conversion.
