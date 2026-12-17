# 1. Signal flow and boundaries

## Circuit map

| Sheet | Model boundary | Observables |
| --- | --- | --- |
| 1 | J10 and J3 through drive 1 | RAW_IN_1, IC2B, IC2C, IC6B, IC6A, IN_1 |
| 2 | J16 and J9 through drive 2 | IN_2_NORMALIZATION, IC1B, IN_2 |
| 3 | Filter 1, resonance, frequency and mode | F_CV_1_PRE, HP_1, BP_1, LP_1, OUT_1, J12 |
| 4 | Filter 2 and SW1 coupling | HP_2, BP_2, LP_2, OUT_2, J14 |
| 5 | Dual routing crossfader | TOPOLOGY_CV, IN_2_NORMALIZATION, OUT, J13 |
| 6 | Power and reference rails | VCC, VEE, AREF_+5, AREF_-5 |

Model voltages relative to signal ground, in volts. Use ideal ±12 V supplies and ±5 V references initially. Record source and load impedances for each measurement. Compare unloaded internal nodes with unloaded jacks first. Add finite loads separately to check output resistors and switched input loading.

## Processing order

1. Read controls, patch state and CVs. Compute both frequency controls including coupling.
2. Drive and filter the raw first input. Form its mode-selected output before the jack resistor.
3. Route the raw first input and first output into the second input normal. An inserted plug replaces that normal even when the external voltage is zero.
4. Drive, filter and morph channel 2. Compute MAIN from the two internal outputs. Keep individual outputs active at every routing setting.

Preserve DC through the audio path. Run simultaneous modulation through every subsystem. Internal routing must not introduce a host-sample delay between filters. External feedback through Rack cables follows host timing.
