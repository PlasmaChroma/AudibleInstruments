# 2. Device assumptions

Use [the parts list and manufacturer references](../README.md) and [current limitations](../spice/README.md). Model the nominal circuit at 27 °C. Publish parameter choices with each reference. A vendor file stays local and its identity must be reproducible.

| Device | Starting model | Required evidence before relying on it |
| --- | --- | --- |
| V2164 | Current gain A = 10^(-Vc/0.66), Vc in volts, 5 kΩ control load, virtual-ground input, gain bounded at −100 and +20 dB (+27.27 dB for the [drive signal cell](../spice/README.md#scope-trace-check)) | See the [trial model](../spice/README.md#v2164-current-and-frequency-tests) for gain, slew, bandwidth and compression. Verify output compliance. Compare with datasheet curves under their stated bias and supply conditions. |
| OPA1678/79 | [One-pole limited model](../spice/models/analog.lib) | Compare slew, saturation and recovery against TI OPA167x in representative closed loops, including the drive servo. Flag convergence failures. |
| TL074 | TI macro-model tested on pitch and resonance CV paths | Verify pin order, feedback polarity, diode rectification, CV bandwidth and rail recovery on ±12 V. |
| BZT585B5V1TQ | [Corrected vendor breakdown](../spice/models/breakdown.lib) for preferred nonlinear comparisons | Verify both reverse currents and shared resistance. Preserve orientation and number of devices for each limiter. |
| 1N4148WT | [Typical curve fit](../spice/models/1n4148wt.lib) for the corrected folder, generic diode for CV clamps | Bound forward voltage and capacitance effects at actual branch currents. Treat alternate 1N4148 models as sensitivity cases. |
| LM4040 and passives | Ideal references and nominal BOM values | Check rail loading and finite control impedances. Use specified tolerances where known. |

A gain bound alone does not model VCA current overload. Measure peak input and output currents in each use, including feedback and crossfading. Mark excursions beyond characterized conditions. Compare publicly specified alternatives only under matching test conditions. Do not fit one device to another device's distortion numbers.

[Streams](../../src/Streams/analog_engine.hpp) provides an independent code check of the nominal gain law and maximum gain. The same datasheet assumptions in two implementations do not validate the physical response.
