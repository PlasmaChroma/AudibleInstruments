# Blades prototype and tests

[Module and panel wiring](../../src/Blades.cpp) · [Standalone engine](../../src/Blades/engine.hpp) · [Rack and circuit audit](rack-audit.md) · [Engineering targets](../spec/README.md) · [CPU and numerical benchmarks](performance.md) · [Polyphonic benchmarks](polyphony.md)

This implementation uses the corrected 27 °C drive reference and a nonlinear filter with a voltage-dependent charge model. Both channels share one set of component values. By default the engine runs the series path at the Shelves oversampling rate (3× at 44.1/48 kHz, 2× at 88.2/96 kHz, 1× at 176.4/192 kHz). Pitch, resonance, drive, mode and routing use interpolated controls at the oversampling rate. The core uses [one or two integration steps](performance.md#adaptive-integration) per internal sample, depending on cutoff and resonance. The SHIFT tooltip shows semitones relative to filter 1. Rack bypass connects each input to its individual output and IN 1 to MAIN.

All three modes use [triangular wavefolder averaging](fold-alias.md). The report covers aliasing, gain accuracy and CPU cost.

## Processing quality

Right-click Blades and choose **Processing quality**. Rack saves the choice per module in the patch. New modules and patches without a recognized setting use High.

| Rack rate | High | Balanced | Economy |
| --- | --- | --- | --- |
| 44.1 / 48 kHz | 3× | 2× | Native |
| 88.2 / 96 kHz | 2× | 144 kHz | Native |
| 176.4 / 192 kHz | Native | Native | Native |

Other rates retain the original rate conversion. When switching between different processing paths, the module fades out for 2 ms, clears the filter history and fades back in for 2 ms. This restarts self-oscillation. Changes that use the same path leave the running filters alone.

High gives the closest overall match to the circuit, particularly with fast CV and strong wavefolding. Balanced reduces CPU use with a modest increase in aliasing. Its 144 kHz path adds roughly 0.1 ms of delay compared with High. Economy is useful for large polyphonic patches. At 44.1 and 48 kHz expect more aliasing and larger changes in high-frequency response and audio-rate modulation. All presets keep the nonlinear drive and filter model.

Pass `--quality` to the [Rack benchmark](benchmark.cpp) to [compare](../reference/cpu-quality.csv) all three presets at 48 and 96 kHz with 1, 4, 8 and 16 voices.

## Reproduce on Linux

Run from the repository root with a sibling Rack SDK. The included table compiles without Python or ngspice.

```sh
mkdir -p blades/.work
make -j4
g++ -std=c++11 -O3 blades/tests/engine.cpp -o blades/.work/engine-test
blades/.work/engine-test
g++ -std=c++11 -O2 -I../Rack-SDK/include -I../Rack-SDK/dep/include blades/tests/rack.cpp ./plugin.so -L../Rack-SDK -lRack -o blades/.work/rack-test
LD_LIBRARY_PATH=../Rack-SDK blades/.work/rack-test
```

The standalone tests compare seven static drive configurations with the [corrected DC checkpoints](../reference/corrected-zener/), compare the antiderivative against numerical quadrature, check complex small-signal transfer at five mode settings, exercise the switched input and routing endpoints, and check two coupled oscillators at five host rates. The SDK test instantiates the model from the compiled plugin without a GUI. It checks channel expansion, mono broadcast, patched silence, light states, modulation and sample-rate changes. For the independent panel render see [panel instructions](../panel/README.md).

To regenerate the compiled table, complete [vendor model setup](../spice/README.md) and run `python3 blades/analysis/drive_table.py`. The script sweeps positive input at maximum drive, divides the curve into a fine linear grid and logarithmic tail, and stores the clipped and folded voltages. The runtime mirrors the negative half. R80 mixes the two outputs after shaping. The difference between input and clipped voltage also estimates feedback diode current for the implicit filter solver.

See the [DSP validation report](validation.md) for the independent circuit comparisons, transient checks, alias measurements and remaining uncertainties. The [large-signal report](large-signal.md) compares the filter and output stage with the TI amplifiers. The [modulation report](modulation.md) describes the control circuits, passive tolerances and recovery tests.

## Rack voltage checks

The [headless test](rack.cpp) checks all three processed outputs against
the [±12 V port limit](../spec/10-rack-integration.md#port-protection).
At 96 kHz in each quality mode it compares two voices sample by sample.
One gets oversized and nonfinite inputs on all 13 ports. The other gets
the expected bounded voltages. Both then receive the same audio to check
recovery. The standalone engine does not apply these Rack port guards.

## Remaining approximations

- The spectral check measures unwanted energy at MAIN. The control servos use bounded gain models. Recovery from physical op-amp overload remains unverified. The drive and mixer poles share one smoothing stage after the interval average.
- The filter uses a trapezoidal solve of the two nominal integrators and a nonlinear feedback current derived from the drive limiter. The oscillation seed, rail limits and output limiter are provisional. The [first filter bench](../spice/README.md#filter-1-at-forced-control-voltages) shows a high-frequency discrepancy due to modeled Zener capacitance. The two-channel patch bench includes routing and morph with forced filter controls. Pitch and resonance conditioning are checked separately.
- R80/R81 assume 10% electrical travel at noon. The mixer and resonance controls include nominal pot loading. Trim settings and the frequency scale remain assumptions. The model uses nominal components without unit-to-unit drift. No measurements from physical hardware are available.
