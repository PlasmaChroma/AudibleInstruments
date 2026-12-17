# Blades engineering specification

The target is a reproducible emulation of the nominal Blades v4.0 circuit in VCV Rack. Acceptance uses published behavior, independent circuit calculations and converged simulations. Physical measurements are outside the available evidence. A passing implementation may claim agreement with the documented model within stated bounds. It cannot claim a measured match to any individual unit.

## Evidence and scope

- **Documented** means the [manual](https://pichenettes.github.io/mutable-instruments-documentation/modules/blades/manual/) or [specifications](https://pichenettes.github.io/mutable-instruments-documentation/modules/blades/) describe the behavior. Use the manual for user controls and patching.
- **Circuit** means the [six-sheet schematic](https://pichenettes.github.io/mutable-instruments-documentation/modules/blades/downloads/blades_v40.pdf) or [v4.0a BOM and board](https://github.com/pichenettes/eurorack/tree/82868308adc016b5fb9ca1acd2ed5cb698fac4cc/blades/hardware_design) specifies wiring or values. Check the board if a crossing or fitted part is ambiguous. Record discrepancies before choosing a value.
- **Derived** means a prediction under explicit simplifying assumptions. Use these to catch sign, scaling and wiring errors before fitting DSP.
- **Simulated** means a result tied to a deck, revision, stimulus and solver settings. The first drive channel has regression data. The [first filter core](../spice/README.md#filter-1-at-forced-control-voltages) has small-signal and onset checks at forced control voltages.
- **Proposed** covers design decisions, tolerances and calibration choices in these chapters. Keep those choices separate from source data. Future hardware evidence could refine them but is optional.

See the [reference setup and hardware attribution](../README.md) and [SPICE instructions](../spice/README.md). The [first Rack implementation](../tests/README.md) uses the derived filter equations while transistor and circuit validation remains open. The following chapters describe the engineering targets.

## Chapters

1. [Signal flow and boundaries](01-system-architecture.md)
2. [Device assumptions](02-component-models.md)
3. [Drive and wavefolder](03-drive-wavefolder.md)
4. [Filter equations](04-filter-core.md)
5. [Resonance and oscillation](05-resonance.md)
6. [Mode morphing](06-mode-morphing.md)
7. [Routing](07-routing.md)
8. [Control voltages and calibration](08-control-voltage.md)
9. [Real-time DSP](09-dsp-architecture.md)
10. [Rack integration](10-rack-integration.md)
11. [Validation and proposed tolerances](11-validation.md)
12. [Implementation order](12-implementation-plan.md)
