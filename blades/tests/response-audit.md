# Blades gain errors, aliasing and jack loads

Keep the current filter, routing coefficients and quality settings. Extend
the measurement window for the asymmetric patch sweep. These checks use
the engine at `9e82e3b` and nominal circuit simulations at 27 °C. No
physical module was measured.

## Gain errors

The [extended sweep](rack-audit.md) measures 24 asymmetric patches at 48
and 96 kHz, each at 100 frequencies on OUT 2 and MAIN. It matches the
resting cutoffs before applying CV. The [miss table](../reference/gain-errors.csv)
includes every point outside ±0.25 dB in either the original 100 ms
capture or the new 300 ms capture. Patch numbers start at zero.

| High patch | Original misses | At 300 ms | Largest remaining absolute error | Cause or dominant contribution |
|---|---:|---:|---:|---|
| 20 | 170 | 0 | — | The impulse response was truncated |
| 8 | 30 | 30 | 0.266 dB | MAIN combines two slightly high channel responses |
| 17 | 12 | 12 | 0.257 dB | Channel 2 and its normal feed both add gain |
| 23 | 22 | 22 | 0.261 dB | The same combined error appears on OUT 2 and MAIN |
| 4, 11, 12 | 9 | 9 | 0.631 dB | MAIN cancellation of 18–28.4 dB magnifies small channel differences |

The original capture cut off patch 20's ringing, shifting gain by up to
0.2423 dB. At 300 ms, High passes **9,527 of 9,600** points. No new
misses appeared. Doubling to 600 ms changed every High reading by less
than 0.00001 dB. Reducing the impulse from 10 µV to 1 µV changed each
by less than 0.001 dB. The [runner](../analysis/rack_audit.py) keeps the
same seed (8132), 100 Hz spacing and 0.01 V/V reference floor. The
original 8,000 matched points use a separate set of patches.

The [diagnostic](../analysis/gain_errors.py) also injects directly at IN 2
with IN 1 silent. Dividing the normalled OUT 2 transfer by that direct
response isolates the normal feed. Multiplying the direct MAIN/OUT 2
ratio by normalled OUT 2 recovers channel 2's complex contribution to
MAIN. Subtract it to recover channel 1. Cancellation compares the sum
of the individual magnitudes with the magnitude of their sum.

At the worst point (patch 12, 1.9 kHz, 96 kHz host), MAIN is only
0.0382 V/V after 24.2 dB of cancellation. Channel gain errors of +0.136
and +0.066 dB combine with a −1.06° relative phase difference to give
−0.631 dB at MAIN. Keep this miss visible. The other 64 misses outside
the cancellation group exceed the target by at most 0.0161 dB. A global
gain adjustment would also move the original matched responses.

## Spectral reference

The [spectra](../reference/spectral.csv) use the same 3,070 Hz sine,
18 kHz tuning, 0.2 V resonance and LP mode as [validation](validation.md).
Test clipping at 43% drive and full folding at maximum drive. Analyze
the last 100 ms of 200 ms at MAIN. The reported dB ratio compares RMS
outside the six harmonic bins with their combined RMS through 20 kHz,
excluding DC. Lower is better. This metric misses aliases that land on
harmonics and includes any residual transients.

| Full fold | High | Balanced | Economy |
|---|---:|---:|---:|
| 48 kHz, 0.1 V peak | −108.21 | −82.44 | −43.34 |
| 48 kHz, 1 V peak | −49.00 | −41.08 | −19.24 |
| 48 kHz, 5 V peak | −54.24 | −45.25 | −40.69 |
| 96 kHz, 1 V peak | −55.42 | −48.97 | −40.93 |
| 96 kHz, 5 V peak | −52.03 | −53.94 | −45.29 |

At 48 kHz and 1 V peak the strongest unwanted bins match folded
harmonics exactly. Economy gives 14,230 Hz (48,000 − 11 × 3,070),
Balanced gives 13,110 Hz (96,000 − 27 × 3,070) and High gives
18,130 Hz (144,000 − 41 × 3,070). The 5 V test alone understates the
Economy tradeoff. High remains the default. Balanced wins one 96 kHz
case here, so more oversampling does not guarantee a lower ratio at
every level.

The [probe](spectral.cpp) runs the production conversion paths at host
rates. A separate native sweep bypasses the host filters and doubles the
engine rate from 192 kHz to 6.144 MHz. This avoids reusing the 768 kHz
filter coefficients above their design rate. At full fold and 5 V the
native residual falls from −75.26 to −89.07 dB between 384 and 768 kHz,
then to −108.76, −135.93 and −141.71 dB.

The useful convergence test is how much the reference could affect the
host measurement. The [script](../analysis/spectral.py) checks the final
two rates across all six stimuli. The change in the six harmonic RMS
magnitudes, measured as a vector relative to total harmonic RMS, is
below −92.8 dB. The larger nonharmonic RMS of the two rates is at most
−129.0 dB relative to the final harmonics. For coherent windows, retaining
the common 10 Hz bins through 20 kHz is an ideal band limit. By the
triangle inequality, subtracting either reference can change the host
nonharmonic RMS by at most the corresponding reference residual, for any
delay. This resolves the strong folding comparisons. Very low readings
near the numerical floor should not be ranked. The test does not
establish a broadband alias limit or a hardware distortion floor.

The [wavefolder experiment](fold-alias.md) tests an alternative drive
integration method at the existing internal rates.

## Jack loads

The [PCB check and TI AC sweep](../analysis/jack_loads.py) verify 1 kΩ
outside feedback on R191/J12 (OUT 1), R193/J14 (OUT 2) and R192/J13
(MAIN). Drive both LP inputs coherently with the same small signal, set
routing to 75%, terminate the normal in 30 kΩ and load all three jacks
equally. The model uses two copies of the channel 1 morph circuit,
the routing circuit and fixed rails. Sweep 121 logarithmic points from
20 Hz to 20 kHz. These loads are scenarios, with 30 kΩ representing
another Blades audio input. Capacitance is in parallel with the load.

| Load per jack | Change at 20 Hz | Change at 20 kHz |
|---|---:|---:|
| 100 kΩ | −0.086 dB | −0.086 dB |
| 30 kΩ | −0.285 dB | −0.285 dB |
| 10 kΩ | −0.828 dB | −0.828 dB |
| 100 kΩ and 200 pF | −0.086 dB | −0.089 dB |
| 10 kΩ and 1 nF | −0.828 dB | −0.884 dB |

All [jack responses](../reference/jack-loads.csv) follow the expected
divider relative to the internal output. The internal outputs moved by
less than 0.00014 dB and the normal by less than 0.00005 dB. Keep the
unloaded Rack gain. For a physical comparison include the receiving
impedance at the jack. This small-signal test excludes output current
limiting and shared supply effects.

## Reproduce

From the repository root use a current Rack plugin build, the sibling
Rack SDK and the [local vendor models](../spice/README.md#board-component-comparisons).
The scripts write CSV files under `blades/.work`. The full Rack audit
also regenerates the three-preset holdout counts.

```sh
python3 blades/analysis/gain_errors.py
python3 blades/analysis/spectral.py
python3 blades/analysis/jack_loads.py
```
