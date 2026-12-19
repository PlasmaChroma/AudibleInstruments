# Blades modulation and component sensitivity

The current measurements include the updated folder curve and routing delay. These tests use the nominal 27 °C model and the [corrected Zener setup](../spice/README.md#corrected-zener-comparison) except for the explicit temperature sweep. No hardware measurements are included.

## Reproduce

Run from the repository root. Default output goes to `blades/.work/`. Add `--write` to refresh tracked data.

```sh
python3 blades/analysis/modulation.py --reuse --baseline
python3 blades/analysis/modulation.py --reuse
python3 blades/analysis/modulation.py --jobs 6
python3 blades/analysis/shift.py
python3 blades/analysis/sensitivity.py
python3 blades/analysis/junctions.py
```

The first two commands use the tracked [SPICE measurements](../reference/modulation-spice.csv). The baseline command extracts the four required runtime files from Git at `6b21671` into a temporary directory. The third command regenerates the reference from the circuits and compares the current engine. The standalone and Rack tests are in the [test instructions](README.md).

## Audio-rate modulation

A 0.1 V peak, 1.1 kHz sine drives the first channel. The second output is grounded at the routing mixer, corresponding to a silent second channel. Measure MAIN with one modulator at a time. The default patch uses 43% drive, no fold, 2 kHz nominal frequency, 0.45 V resonance port voltage, LP mode and routing fully left. Drive CV replaces the normal voltage. Pitch and resonance stages use ideal DC offsets to retain the same operating point while preserving their nominal control loads. These tests do not establish the absolute tuning of the frequency pot.

The bench runs 29 patches at 44.1, 48, 88.2, 96 and 192 kHz. CV amplitudes are 0.5 V peak at 1.7 and 11.3 kHz, 1.5 V at 5.3 kHz and 0.8 V at 7.7 kHz. The last group was added after the initial servo implementation. Use a coherent 10 ms window after 10 ms in SPICE and 90 ms in DSP. Check convergence with 0.5 and 0.25 µs maximum timesteps, allowing 0.5% relative plus 1 µV absolute. The tables record signed magnitude error in dB at the carrier and first sidebands. Lower means modulation frequency minus carrier. The 1 dB maximum sideband guard is a regression limit selected after the experiment.

| CV path | [Previous mean absolute error](../reference/modulation-before.csv) | [Current mean absolute error](../reference/modulation.csv) | Current maximum |
| --- | ---: | ---: | ---: |
| Routing | 2.676 dB | 0.077 dB | 0.320 dB |
| Mode | 0.482 dB | 0.188 dB | 0.878 dB |
| Drive | 0.392 dB | 0.076 dB | 0.421 dB |
| Pitch | 0.241 dB | 0.089 dB | 0.507 dB |
| Resonance | 0.176 dB | 0.091 dB | 0.574 dB |

Across the 290 sideband magnitudes the mean absolute error fell from 0.914 to 0.107 dB. The 7.7 kHz cases alone improved from 0.978 to 0.060 dB. It excludes phase, higher-order products and simultaneous CV. Mean absolute carrier errors for pitch and resonance increased from 0.016 and 0.023 dB to 0.027 dB each. The largest sideband discrepancy occurs around the transition between the two mode servos.

### Implementation

- The engine interpolates six host samples using a fifth-degree Lagrange polynomial before the internal circuit solve. This introduces three host frames of control delay. Startup uses a constant initial history. The fold control remains at host rate.
- Pitch, resonance and routing use trapezoidal filters for 30 kΩ, 20 kΩ and 100 kΩ with 220 pF respectively. The 10 kΩ FM attenuverter sees the 100 kΩ input resistor and two virtual grounds. Its signed response at setting a is a / (1 + 0.025 (1 − a²)).
- Gain g in the mixer control cell follows dg/dt = K g (target − g), with K = 3.488765 Iref / C. Solve for 1/g exactly over each held target. The references are 25 µA for both mode cells and the switched normal, and 50 µA for MAIN and drive. The drive divider reduces K by 3.02. The reciprocal is bounded at 100000 and the output gain remains limited. This approximation omits detailed diode clamps, op-amp overload and leakage.

## SHIFT

The [sheet 3 and 4 reconstruction](../spice/subcircuits/shift.lib) uses nominal cutoff trim and open R184/R188. The [24-case sweep](../reference/shift.csv) drives each input from −1 to +1 V and checks the phase at 10 kHz. With coupling enabled, a volt on input 1 produces 11.997 semitones at channel 2. The path goes through two conditioning stages. The simulated phase lag is 46.1° versus 22.9° for channel 2's own V/oct input. At half positive FM the measured slope is about 5.89 semitones/V.

The loaded R87 wiper and the R54 reference predict a **+3.42 semitone offset** with both knobs at noon and SHIFT engaged. This conflicts with the [manual](../docs/manual.html). Real pot alignment and calibration are unknown. The engine retains the documented noon unison and applies the additional pitch pole only to the coupled signal. The regression checks the extra pole by independently computing its complex response and driving the absolute patch with the adjusted pitch.

## Oscillation onset

Finite op-amp bandwidth shifts the zero-damping boundary. The DSP uses a first-order expansion at the BP phase crossing, with r = nominal frequency / 16 MHz and c = 2π f × 30 kΩ × 100 pF. The LP return through the summing amplifier and integrator contributes −(3.1 + 1) r. The BP integrator and 0.1 feedback contribute −(1 − 0.1 × 3.1) r / (1 + c). This approximation targets the nominal small-signal boundary. It does not simulate a full op-amp.

Near self-oscillation the filter takes two half steps at each internal sample and averages the results to resolve peaks near limiting. The standalone test bisects the DSP boundary and checks actual decay or growth with a 2 mV pulse at ±3 mV around each [SPICE threshold](../reference/onset.csv). Over six pitches and four internal rates the largest boundary error fell from about 15.2 mV to 0.691 mV. The [op-amp sensitivity experiment](validation.md#onset-and-model-sensitivity) limits confidence at high frequencies.

## Tolerances and recovery

- The [passive sweep](../reference/passives.csv) uses the 1% limits in the [v4.0a BOM](../hardware_design/Blades.xlsx). At nominal 1 kHz and resonance-cell gain 0.15, individual changes shift the BP crossing by up to 8.7 cents. The two aligned corners put R115 at one limit and R131, R132, R110, C62 and C63 at the other. They span −51.6 to +51.9 cents. R122 and R142 mainly change damping. Active cells and references are fixed. These are deterministic extremes, with no assumed distribution or random drift in the module.
- The [temperature sweep](../reference/temperature.csv) uses full drive and fold. Between 10 and 45 °C the simulated folded output at +5 V input changes from 4.48 to 7.44 V. The RMS of the final three cycles of a 5 V peak 1 kHz sine changes from 3.68 to 6.77 V. The diode models and reverse-current adapter have temperature behavior. The VCA law and amplifier parameters are fixed. The runtime retains its 27 °C curve.
- The [recovery bench](../reference/recovery.csv) uses 2 kHz LP and a 0.45 V resonance port. Apply +15 and −15 V for 1 ms each, or hold a 0.2 V input and gate drive CV at −5 V for 2 ms. Return to zero stimulus at 3 ms with 1 µs transitions. Measure the last excursion beyond 1% of the level change from the settled output. Check SPICE peak and settling time at two maximum timesteps. The audio overload settles in 2.118 ms in SPICE and 2.17–2.21 ms in DSP, including resampling.
- The original idealized op-amp clips its output at ±11 V but its internal pole reaches an artificial 7.6 kV during the negative CV gate. The current default uses a 1 Ω shunt that beyond the rails limits the internal pole to 11.01 V. Gate recovery changes from 2.839 to 2.236 ms. The DSP gives 2.245–2.313 ms. Physical overload recovery remains uncertain.

## Diode charge experiment

The [isolated pair](../reference/junctions.csv) drives D21 and D24 with a sine voltage at 1 and 10 kHz from 50 mV to 4 V peak. After 39 cycles, extract the cosine coefficient of current at harmonics 1 and 3. Divide by harmonic angular frequency and the input peak voltage to express each quadrature term in pF. The third term is a signed harmonic coefficient. It is not a physical capacitor. Doubling the sample count from 256 to 512 per cycle changes the coefficients by less than 0.02 pF. The common node can drift, so this is a finite-duration experiment.

Below 0.4 V the measured fundamental stays close to 100 pF and the third term is nearly zero. A trial with normalized charge b × (0.66 + 0.34 / (1 + v²)), where v = max(0, |b| − 0.55) / 0.9, reduced fundamental RMS error from 4.41 to 1.48 pF but increased third harmonic RMS error from 2.09 to 2.61 pF. In a temporary DSP implementation the single LP patch at 1 V peak gave about −88 dB THD, compared with −71 dB for the retained model and −67 dB in SPICE. The runtime keeps the original charge law. The measured dependence on frequency and bias suggests a model with a separate midpoint state would be needed to capture both effects.
