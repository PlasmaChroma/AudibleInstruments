# Blades SPICE reference

This first baseline covers [sheet 1](../docs/blades_v40.pdf) from J10 to IN_1 at IC2A pin 1, before the filter. It includes J3 switching, the drive servo, VCA, feedback limiter, both diode folders and the response mixer. It excludes the indicator, jack protection, downstream load, filters, routing and second channel. Results are nominal simulations at 27 °C. No hardware measurements have been used.

![Drive transfer and detail around zero](../reference/drive.svg)

## Reproduce

Run from the blades directory with Python 3, NumPy and ngspice. Tested with NumPy 1.26.4 and ngspice 42. The script prefers a local executable under .work/ng/usr/bin and otherwise searches PATH. To recreate the local installation on Ubuntu 24.04, run `mkdir -p .work && (cd .work && apt-get download ngspice && dpkg-deb -x ngspice_*.deb ng)`. No system install is needed.

```sh
python3 analysis/drive.py
```

The runner creates temporary decks under .work, checks DC symmetry, normalization, mute, gain law, fold count, timestep convergence and the saved CSVs. To deliberately update the reference after a model change, run both commands below and review the differences.

```sh
python3 analysis/drive.py --write
python3 analysis/plot.py
```

The [standalone deck](testbenches/drive.cir) defaults to full drive and folding. Running it from blades with ngspice -n -b writes transfer.dat and waveform.dat in the current directory. The Python runner isolates those files.

## Test conditions

Each [reference](../reference/) sweep covers −5 to +5 V in 5 mV steps. Columns follow the input, J3 tip, IC2B control output, IC2C clipped signal, IC6B and IC6A outputs, then IC2A. The sine file contains the mixer outputs for a 1 kHz, 5 V peak sine starting at zero, sampled every 2 µs for 4 ms including the endpoint. For spectral comparisons use the last two cycles excluding the endpoint (rows 1000 through 1999, zero-based). Time is in seconds and signals are in volts.

| Case | R17 drive | R80 electrical fraction | J3 |
| --- | ---: | ---: | --- |
| minimum | 0 | 0 | open |
| near_unity | 0.43 | 0 | open |
| clip | 1 | 0 | open |
| blend | 1 | 0.1 | open |
| fold | 1 | 1 | open |
| patched_zero | 0 | 0 | 0 V |
| patched_2v | 0 | 0 | 2 V |

R80 is an audio taper with its wiper grounded. The fraction specifies the resistance from the lower terminal to ground divided by 10 kΩ. The blend setting is illustrative. Its mechanical position remains unknown. R17 includes wiper loading. Open J3 sees approximately 2.27 V from R182 and R22 with the servo in regulation. The [manual](../docs/manual.html) describes this as 2 V. The 43% test approximates 11 o’clock and gives 0.990 V/V near zero at IN_1. Full folding changes slope near +50 mV and +315 mV with mirrored turns below zero.

## Model assumptions and checks

- [Drive netlist](subcircuits/drive.lib) uses schematic designators and nominal values from the [parts list](../hardware_design/Blades.xlsx). Supplies are represented by fixed headroom and ideal ±5 V references.
- [V2164](../datasheets/v2164.pdf) uses virtual-ground current sensing, −33 mV/dB, 5 kΩ control loading and hard gain bounds of −100 to +20 dB. The IC4A control divider includes that load. Changing the assumed loading from 4.5 to 5.5 kΩ changes full-drive IC4D gain from 9.59 to 8.26. This is a sensitivity experiment, not a specified tolerance. Current overload, bandwidth, noise, feedthrough and mismatch are unmodeled. Large-signal gain and clipping need bench validation.
- [OPA167x](../datasheets/opa167x.pdf) uses a single pole, 16 MHz gain bandwidth, approximate slew limiting and ideal output drive with ±11 V clipping. Recovery from saturation is unreliable, particularly with negative DRIVE CV. The present cases use static controls only.
- The [device models](models/analog.lib) use provisional diode parameters. The Zener knee at low current and the 1N4148 forward curves directly influence fold positions. Validate those against measurements before treating them as hardware targets.
- Reducing the maximum integration step from 50 to 25 ns changed the full-fold sine by at most 0.268 mV at the sampled points. This checks numerical stability for this stimulus only.

## Optional vendor Zener comparison

Download the [Diodes Incorporated BZT585B5V1TQ SPICE model](https://www.diodes.com/part/view/BZT585B5V1TQ) and place the original file at `blades/.work/vendor/BZT585B5V1TQ.spice.txt`. Keep its original line endings. The runner checks the SHA-256 of the 2018-04-13 revision. The model is excluded from Git and is unnecessary for the default tests.

From the repository root, run the following command with ngspice 42.

```sh
python3 blades/analysis/drive.py --vendor-zener
```

The runner substitutes the manufacturer's BZT585B5V1T subcircuit for D4 and D5 in a temporary deck. It retains the baseline 1N4148 and op-amp models. All seven cases run at full resolution. Every tenth sample is checked against [separate checkpoints](../reference/vendor-zener/) at 50 mV DC or 20 µs transient spacing. Adding `--write` in this mode updates only these checkpoints.

| Measurement | Default | Vendor Zener |
| --- | ---: | ---: |
| Small-signal gain at 43% drive (V/V) | 0.9898 | 0.9902 |
| IC2A output at +5 V input, maximum drive and fold (V) | 5.439 | 6.462 |

PSpice compatibility mode handles T_ABS. ngspice 42 reports that it ignores IBVL and TBV1 on both devices. The [PSpice diode reference](https://rincon-mora.gatech.edu/spice/pspice.pdf#page=133) identifies these as the low-level reverse breakdown knee current and linear breakdown voltage temperature coefficient. The knee affects the clipping region, and this run does not establish the error relative to PSpice or hardware. The test stops if the ignored parameter list changes so the numerical comparison can be reviewed.

## Corrected Zener comparison

Use this variant for nominal D4/D5 clipping estimates. It requires the same unmodified vendor file as the comparison above. Run from the repository root.

```sh
python3 blades/analysis/check_breakdown.py
python3 blades/analysis/drive.py --corrected-zener
```

The first command works without the vendor file. It checks the two reverse currents independently and together through 2.05 Ω at 111 voltages from 4.55 to 5.10 V at each of 17, 27, 37 and 47 °C. The second checks the entire drive circuit at 27 °C against [dedicated checkpoints](../reference/corrected-zener/). Append `--write` to the second command only to refresh those checkpoints.

The [adapter](../analysis/drive.py) reads the pinned DR2 model card into memory. It preserves the other two vendor branches and the DR2 forward diode. It moves DR2's series resistance outside the intrinsic junction, disables native breakdown on that diode and connects [two reverse current sources](models/breakdown.lib) across the junction. Both currents therefore see the same voltage after the series drop. The vendor file remains unchanged.

Following the [PSpice Reference Manual, pp. 133–135](https://rincon-mora.gatech.edu/spice/pspice.pdf#page=134), for positive reverse junction voltage V and temperature T in °C,

```text
BV(T) = BV × (1 + TBV1 × (T − 27))
VT = k × (T + 273.15) / q
Irev = IBV × exp((V − BV(T)) / (NBV × VT))
     + IBVL × exp((V − BV(T)) / (NBVL × VT))
```

NBVL defaults to 1. The model uses a linear continuation above an exponential argument of 12 to limit extreme solver trial values. The verified range stays below this threshold. The nominal temperature is fixed at 27 °C.

At +5 V input, maximum drive and full fold, the corrected IC2A output is 5.718 V versus 6.462 V with both terms ignored. TBV1 contributes zero shift at nominal temperature. The reconstructed breakdown equations have been checked numerically. Native PSpice and hardware validation remain open, including temperature behavior of the rest of the circuit.

## Filter 1 at forced control voltages

Run `python3 blades/analysis/filter.py` from the repository root. Add `--corrected-zener` to include the local BZT585B5V1TQ comparison. This uses the vendor file described above. The [testbench](testbenches/filter.cir) and [sheet 3 core](subcircuits/filter.lib) stop at the three internal filter nodes. They exclude the panel controls, frequency calibration, drive, output mixer and channel 2.

The script chooses VCA control voltages for ideal frequencies of 100 Hz, 1 kHz, 10 kHz and 18 kHz. At each frequency it tests resonance cell gains of 0.04, 0.06, 0.15 and 0.5. It finds the zero crossing of the imaginary part of the inverse BP transfer. The real part there estimates damping. Interpolating the sign change in damping gives a local estimate of onset. The AC tests repeat at twice the frequency resolution. Unstable operating points are used only to linearize around zero.

At the nominal 1 kHz setting a 10 mV, 50 µs pulse tests both sides of the estimated onset. The script checks the envelope growth and decay signs and repeats with half the maximum timestep. For the corrected model the onset estimate is 0.85778 V on the resonance cell, with slopes of +31.02/s and −30.94/s at gains 0.005 below and above the crossing. This test ends before nonlinear settling.

### Results with ngspice 42 at 27 °C

BP zero-phase frequency in Hz at resonance cell gain 0.15, all controls fixed at the same voltages across columns.

| Ideal | Zero junction capacitance | Generic 80 pF per device | Vendor 200 pF per device |
| ---: | ---: | ---: | ---: |
| 100 | 100.00 | 99.96 | 99.90 |
| 1000 | 999.95 | 996.20 | 990.65 |
| 10000 | 9996.84 | 9640.23 | 9170.32 |
| 18000 | 17990.15 | 16882.12 | 15547.30 |

D21 and D24 connect BP to the input of IC16A. At zero bias their equal junction capacitances form a series pair. The first integrator sees an effective capacitance of approximately C62 + A × Cpair. The second keeps C63. For equal integrating capacitors C, the [ideal frequency](../spec/04-filter-core.md) therefore gains a factor of 1 / sqrt(1 + A × Cpair / C). The script checks all measured crossings against this prediction within 0.2%. The corrected variant also changes the diode conduction model. The generic versus zero-capacitance comparison isolates capacitance alone.

This demonstrates sensitivity to assumed zero-bias capacitance. The current DSP uses a memoryless limiter. Do not apply the measured shift as a fixed EQ or global tuning correction. First check bias and signal dependence, actual control loading, and sustained oscillation frequency.
