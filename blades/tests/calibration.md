# Blades calibration and channel audit

The PCB explains the pitch and SHIFT discrepancies under nominal loading.
Rack keeps the published knob range, noon unison and a common upper
limit for predictable tracking across channels and switch positions.
All results below are calculations or simulations
at 27 °C. Factory settings and physical knob alignment remain unknown.

## 1. Frequency

[PCB](../hardware_design/pcb/blades_v40.brd) and [BOM](../hardware_design/Blades.xlsx)
give 10 kΩ linear R86/R87 feeding 44.2 kΩ R156/R158, 30 kΩ feedback,
100 kΩ V/oct inputs and 2 kΩ R196/R195 trimmers. With clockwise fraction
k, the pot has open-circuit voltage −5(1−k) V and source resistance
10kΩ × k(1−k). For zero FM, the ideal active branch is

```
P(k) = 5(1−k) × 30000 / (44200 + 10000k(1−k))
pre = P(k) − 0.3 × V_oct
port = pre × 2500 / (2500 + trim)
f = 10^(−port/0.66) / (2π × 30000 × 220 pF)
```

Two nominal 5 kΩ control inputs in parallel give the 2500 Ω load.
For 1 V/oct the divider must produce 0.66 log10(2) V per input volt.
This fixes trim at 1274.92 Ω. The [trim sweep](../reference/cal-trims.csv)
gives 1199.89 cents/V over ±1 V at noon. Adjusting both to 873.82 Ω
puts noon near Rack's 379 Hz but gives 1343 cents/V. There is no
independent pitch offset trim in this path.

| Knob | Rack parameter (Hz) | Integrator scale (Hz) | BP phase crossing (Hz) |
|---|---:|---:|---:|
| CCW | 8 | 9.49 | 9.49 |
| Noon | 379.47 | 590.32 | 587.04 |
| CW | 18000 | 24123 | 19991 |

[Pitch sweep](../reference/cal-pitch.csv) uses the complete FM/link
network at zero modulation. This explains the small difference from
590.11 Hz with the simpler cutoff deck. The corrected filter uses return
cell gain 0.15. The crossing and the front-panel parameter measure
different things. The [manual](../docs/manual.html) gives endpoints only.
Rack's logarithmic interpolation and the calculated loaded-pot curve both
lack physical calibration. The ideal clamp column records the input CV
where the linear expression for pre reaches zero.

## 2. SHIFT

SW1 P3 connects R62 from channel 1 **before** R196 and R54 from −5 V
to the second FM inverter. While both rectifiers conduct, the second
pre-trim voltage is approximately the first plus P(k2) − 5 × 30/88.7.
At noon the loaded pot contributes 1.606 V against 1.691 V. With matched
trims the predicted upward shift is about 3.4 semitones. The [TI control
sweep](../reference/cal-limits.csv) gives +3.413 at noon with zero CV.

Solving the reference balance gives **47.36% electrical travel**.
[SPICE](../reference/cal-shift.csv) stays within 2.75 cents of unison there
across five channel 1 positions and five V/oct inputs. The independently
clamping top end flattens the transposition. Changing only R195 to
1074.89 Ω nearly cancels the noon offset at zero CV but leaves −66 to
+68 cents over ±1 V. Keep the manual's noon behavior. The predicted
balance point cannot establish the shaft position on a real module.

## 3. Channel comparison and the upper CV limit

The [board reader](../analysis/pcb_audit.py) checks the pinned EAGLE
file, resolves package pad numbers and compares net membership after
reversing amplifier and VCA section order. The mapped subgraphs match
across 143 pairs, 388 connected terminals and 94 nets per side.
This includes drive, fold, filter, morph, tuning, resonance, jacks and
indicator loads. It compares board value fields except for jack string
references and the different LEDs. Routing cells, external connections
to shared circuits, switched input normals and supply bypass networks
are outside the symmetry comparison. Separate checks cover the trim,
switch and jack nets. This does not verify PCB parasitics or device matching.

Three SPICE reference designators were corrected. The second positive
folder diode is D11, the routing feedback capacitor is C11 (220 pF) and
the normal mixer is IC8A. The prior labels D18, C14 and IC1A belong to
other parts. Values and connections are unchanged.

**The surrounding loads differ.** At full clockwise and +1 V on both
V/oct inputs with SHIFT off, the rectifiers stop sourcing current.
R62 and R54 remain connected in series from channel 1's pre-trim node
to −5 V even with P3 disconnected. R147 returns to near virtual ground.
For parallel port resistance L and trim T the limiting voltage is about

```
port1 = −5 × L/(T+L) / (1 + 118700 × (1/30000 + 1/(T+L)))
```

Both bounded and TI TL074 models give −90.98 mV on channel 1 versus
approximately zero on channel 2. Opening R62 in a control run removes
the difference. Engaging SHIFT also removes the negative pull at this
setting. [Varying each port](../reference/cal-load.csv) from 4.5 to
5.5 kΩ and readjusting for octave tracking gives −83 to −99 mV. These
are sensitivity cases. The TI model covers the control amplifiers only.

Passing the two nominal TI voltages into the [corrected filter](../reference/cal-edge.csv)
gives BP phase crossings of 25.97 and 19.98 kHz at return gain 0.15.
At 15 kHz the internal LP gains differ by 3.42 dB. At return gain
0.5 the difference falls to 0.85 dB. The comparison uses linearized
internal nodes. It does not measure MAIN, aliasing or self-oscillation.
Rack caps both integrator settings at the lesser of 24114 Hz and 42%
of internal sample rate. This shared limit is a deliberate software choice.
A patch can switch SHIFT off without gaining extra cutoff range on channel 1.

### Switch comparison

In a [separate simulation](../reference/cal-switch.csv), the R54/R62
junction becomes the switch common. It connects to the summing input
with SHIFT on and directly to ground with SHIFT off, omitting R63.
At full clockwise and +1 V with SHIFT off, the TI model gives −7.2 µV
on channel 1 instead of −90.98 mV. The two arrangements agree within
10 µV at both control ports for the tested noon settings and all tested
SHIFT-on cases. Both retain the loaded-pot offset described above.

This shows the extra range is avoidable in the simulated DC circuit.
It does not establish designer intent, switching noise or hardware behavior.
The reference deck retains the PCB wiring. Rack implements relative tuning
with noon unison directly and does not simulate the alternate switch.

## 4. Routing trim

[Separate AC injections](../reference/cal-routing.csv) at raw input,
OUT 1 and OUT 2 test CCW, noon and CW with zero CV, unloaded MAIN and
30 kΩ loading after R194. Each inversion gain magnitude is approximately
31000 / (30000 + trim). Unity therefore selects 1 kΩ for both R198 and
R139. At CCW and 1 Hz the unwanted OUT 1 contribution to the normal and
OUT 2 contribution to MAIN are both below 56 µV/V. At the trim extremes
(1 mΩ and 2 kΩ) their magnitudes reach about 0.03 V/V. At 8.2 kHz the
nominal leakage is about 0.001 V/V. Real and imaginary coefficients allow
equal and opposite inputs to be evaluated by addition and subtraction.

At noon the loaded normal is 0.9400 raw + 0.0277 OUT 1 and MAIN is
0.4857 OUT 1 + 0.5143 OUT 2 at 1 Hz. Adjusting the trimmers to force a
perfect noon split would disturb endpoint calibration. Keep the existing
unity inversions and 30/31 normal loading.

## Reproduce

From blades, install the [pinned references](../README.md) and local
[Zener and TI models](../spice/README.md#board-component-comparisons).
Use Python with NumPy and ngspice 42.

```sh
python3 analysis/pcb_audit.py
python3 analysis/calibration.py
```

The [runner](../analysis/calibration.py) writes eight cal-*.csv tables
under .work. It checks the divider equations, 301 versus 601 point BP
crossings, both DC sweep directions with halved step for the limit tests,
and low-frequency routing cancellation. Voltages are relative to ground.
Signed semitones are channel 2 relative to channel 1 under the ideal
exponential gain law. R195-only columns hold R196 at 1274.92 Ω.
