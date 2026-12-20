# Blades circuit and Rack consistency check

See [production results](fold-alias.md#production-results) for the current triangular drive. The following comparisons use the previous interval average.

## Board refinement

With the [1N4148WT fit](../spice/README.md#folder-diodes), the model's
small-signal drive delay at high fold is about 7.8 µs at 8.2 kHz.
Retaining the previous routing coefficient produced a 1.93 dB error at
1 mV on the 48 kHz host. A sweep in 0.05 µs increments gave a 7.90 µs
effective delay for the tap. Across both rates and all four amplitudes,
the largest [8.2 kHz error](../reference/board-depth.csv) is 0.672 dB.
This test was used for calibration. At 48 kHz the minimum lies at 8045 Hz
in High and 8075 Hz in SPICE.

| Quality | Matched points within 0.25 dB out of 8000 | Worst absolute error | Additional points within 0.25 dB out of 9600 |
|---|---:|---:|---:|
| High | 8000 | 0.242 dB | 9527 |
| Balanced | 7546 | 0.695 dB | 9007 |
| Economy | 5645 | 5.258 dB | 5923 |

The additional sweep now captures 300 ms. The [gain error analysis](response-audit.md) explains why 170 High misses disappeared after extending the window. The worst absolute error column covers the original 8,000 points.

The largest High RMS error on the six transient patches was 0.117 dB.
The optimization comparison keeps the original revision checks and
compiles a separate adaptive reference with the updated table for the
current engine comparisons. The remaining sections record earlier runs.

## Routing and drive refinement

The baseline sections below describe `aeea37f`. The following results use the revised engine and the same circuit models. No physical module was available.

The first filter led the circuit by about 3.7 µs around the cancellation frequency. To isolate the phase relationship, drive IN 1, leave IN 2 unpatched, disable routing CV and divide the complex OUT 2 response at full series by the response at full parallel. Compare that ratio with the first filter's transfer in the circuit. The shared sample-rate conversion and second filter largely cancel. This estimates the delay needed inside the normal path independently of host latency.

A first-order allpass on that tap accounts for the missing delay. The effective 8.75 µs target includes the drive's existing small-signal delay of about 5.05 µs at high rates. The feed also approximates the finite bandwidth of IC9A. C33 and C32 each see a 62 kΩ feedback resistor and now use trapezoidal one-pole filters. At internal rates below about 99 kHz a two-tap lead compensates excess treble loss from averaging the drive over one sample interval. For analog time constants τ₁ and τ₂ and internal rate f, its coefficient k satisfies k(1+k) = max(0, ¼ − f²(τ₁²+τ₂²)). The coefficient is zero in High at the standard host rates.

| Preset | Within 0.25 dB before | After | Revised 95th percentile | Revised maximum |
| --- | ---: | ---: | ---: | ---: |
| High | 6,743 / 8,000 | 8,000 / 8,000 | 0.201 dB | 0.249 dB |
| Balanced | 6,682 / 8,000 | 7,577 / 8,000 | 0.257 dB | 0.687 dB |
| Economy | 4,724 / 8,000 | 5,656 / 8,000 | 1.781 dB | 5.294 dB |

The 48 kHz High notch moved from 8,165 Hz to 8,015 Hz against 8,040 Hz in SPICE. For the 8.2 kHz sine, the 1 mV error fell from −23.38 to −0.12 dB. The 100 mV case worsened from −0.39 to +0.57 dB. At 1 V and 5 V, errors were −0.07 and −0.13 dB. The updated engine test measures the fundamental at all four levels and both 48 and 96 kHz. Across the six other finite-level patches, High's largest AC RMS error increased from 0.094 to 0.117 dB. The correction targets relative phase and small-signal response. It does not remove aliasing in Economy.

After selecting coefficients, a second sweep used 24 additional asymmetric patches with seed 8132. The sweep covers OUT 2 and MAIN at 48 and 96 kHz, for 9,600 gains per preset. All comparisons use matched resting cutoffs.

| Preset | Within 0.25 dB before | After | 95th percentile before | After |
| --- | ---: | ---: | ---: | ---: |
| High | 6,656 | 9,321 | 0.857 dB | 0.225 dB |
| Balanced | 7,517 | 8,896 | 0.694 dB | 0.311 dB |
| Economy | 5,014 | 5,908 | 3.426 dB | 1.997 dB |

All 698 standard checks and 290 sidebands remained within limits. The maximum standard patch gain error fell to 0.228 dB. The [optimization comparison](../analysis/compare_performance.py) keeps the historical all-output guards through the adaptive integration revision and separately checks current High OUT 1 and both independently patched outputs against that revision. They matched exactly on the tested stimuli. The normal and MAIN intentionally change phase and are checked against the circuit. The Rack patched-silence assertion allows 1 pV for the mixer state and floating-point cancellation.

The [mono CPU runs](../reference/cpu-routing.csv) use the same pinned headless benchmark as the quality tests, in baseline, revised, revised, baseline order. The sum of the 18 case means increased by 3.0%. Individual changes ranged from −0.8% to +7.1%. High at 48 kHz with default settings rose from 3.09% to 3.24% of one thread. Timings include scheduling variance.

## Baseline at aeea37f

Tested the plugin at `aeea37f`. No DSP parameters were changed during this check. The reference is the nominal 27 °C circuit simulation with corrected Zener models. There are no measurements of a physical module.

### Existing checks

- The [standard sweep](validation.md) passed 698 checks. Its other 188 measurements are diagnostic. High's largest error among the 535 reference patch gains was 0.243 dB. The worst internal BP oscillator errors were 2.83 cents and 1.65% peak-to-peak.
- All 290 first sidebands in the [modulation tests](modulation.md) were within 1 dB. The largest difference was 0.823 dB after rounding up. Re-running ngspice reproduced the saved sideband references.
- The corrected drive sweep, filter checks, SHIFT, onset, passive, temperature, overload, standalone engine and headless Rack tests ran successfully. The worst DC drive discrepancy was 2.19 mV and the largest onset discrepancy was 0.691 mV. Stored recovery timings were unchanged. The older recovery table has slightly different DSP peak values.

### Wider comparison

The [audit](../analysis/rack_audit.py) sends physical controls and jack voltages to the [compiled module](rack_probe.cpp). It compares OUT 1, OUT 2 and MAIN with separate ngspice runs. Patches include noon settings, a partial cascade, coupled cutoff with independent CVs, two patched inputs and a heavily folded signal. The external-input patch probes each input independently. For all tests the simulated fold pot uses the same assumed taper as Rack. The resonance and routing CV attenuverters are ideal signed scalings ahead of their modeled control networks.

The matched sweep translates only the two resting frequency biases to Rack's nominal frequencies before applying external CV. The circuit still determines the gain and phase of the modulation. Each preset covers 44.1, 48, 88.2, 96 and 192 kHz. At each rate the sweep measures 100 Hz through 10 kHz in 100 Hz steps, excluding reference gains of 0.01 V/V or less. Each number below is an absolute magnitude discrepancy. These are correlated frequency bins, not independent trials.

| Preset | Within 0.25 dB | Median | 95th percentile | Largest |
| --- | ---: | ---: | ---: | ---: |
| High | 6,743 / 8,000 | 0.120 dB | 0.670 dB | 0.958 dB |
| Balanced | 6,682 / 8,000 | 0.073 dB | 0.572 dB | 0.989 dB |
| Economy | 4,724 / 8,000 | 0.154 dB | 2.881 dB | 7.909 dB |

All three presets stayed within 0.10 dB through 1 kHz in these patches. High's largest discrepancy occurred at OUT 2 with coupling enabled, routing at 68%, 5.7 kHz excitation and a 96 kHz host. Lowering the impulse from 100 to 10 µV changed the measured gains by less than 0.001 dB. Economy's largest discrepancy was at 10 kHz on a 44.1 kHz host. This sweep supplements the existing regression suite. The earlier 535 points use a narrower set of modes and routing positions.

### Identical dial positions

With the cutoff bias translation removed at 48 kHz, High's median gain discrepancy rose to 3.89 dB across 1,600 points. The assumed pot loading, control law and trim predict 590 Hz at noon. Logarithmic interpolation between the [manual's endpoints](../docs/manual.html) gives 379 Hz. The manual specifies noon unison in SHIFT, while the nominal resistor model predicts a +3.42 semitone interval. Absolute calibration remains unresolved. The identical-dial test combines this tuning difference with the signal-path error.

### Finite input levels

Five 500 Hz patches use 0.1 to 5 V peak. The external patch also drives IN 2 at 1.5 kHz. A sixth patch simultaneously moves V/oct 1, FM 2, resonance 1, drive 1, mode 2 and routing at six frequencies from 200 Hz to 1.7 kHz. All have matched resting cutoffs. The measurement uses AC RMS through 20 kHz over a coherent 10 ms window. Halving the maximum SPICE step from 1 to 0.5 µs changed RMS by at most 0.00016 dB.

| Preset | Largest steady RMS error | Largest moving RMS error | Largest moving spectrum error |
| --- | ---: | ---: | ---: |
| High | 0.094 dB | 0.033 dB | 2.93% |
| Balanced | 0.096 dB | 0.033 dB | 2.30% |
| Economy | 0.138 dB | 0.120 dB | 5.83% |

Spectrum error is the Euclidean distance between FFT magnitudes divided by the reference magnitude norm. It excludes DC and phase. Similar RMS levels can hide differences in harmonic content and delay.

### Cancellation near routing noon

A separate follow-up sweep varied the routing knob from 48% to 59% on the fold patch, leaving IN 2 unpatched. At noon, OUT 2 had a much deeper notch in Rack. On a 48 kHz host its local minimum was at 8,165 Hz, compared with 8,040 Hz in SPICE. The small-signal magnitude difference at 8,165 Hz was −29.38 dB. This is a narrow cancellation between the raw input and filter 1 output feeding filter 2. The main sweep above uses 59% routing for this patch.

A separate 8.2 kHz sine test at the same settings confirmed that the effect depends strongly on input level. Values are High's OUT 2 AC RMS relative to SPICE. Halving the maximum SPICE step from 0.5 to 0.25 µs changed RMS by less than 0.009 dB.

| IN 1 peak | 48 kHz | 96 kHz |
| --- | ---: | ---: |
| 1 mV | −23.38 dB | −25.69 dB |
| 100 mV | −0.39 dB | −0.26 dB |
| 1 V | −0.13 dB | −0.33 dB |
| 5 V | −0.11 dB | −0.01 dB |

At 1 mV on the 48 kHz host this is 0.128 mV RMS in Rack versus 1.891 mV RMS in SPICE. The size of that ratio should not be generalized to normal signal levels. A follow-up refinement should isolate the gain and relative phase of the two legs before changing the routing law. The exact depth also depends on unknown hardware trim, component variation and op-amp behavior.

## Reproduction

Use the [Linux SDK setup](README.md) and [ngspice and model setup](../spice/README.md). From the repository root run the following commands.

```sh
make -j4
python3 blades/analysis/validate.py --strict --jobs 5
python3 blades/analysis/modulation.py --jobs 4
python3 blades/analysis/rack_audit.py
```

The last command builds the Rack probe, runs the new comparisons and writes `gains.csv`, `transient.csv`, `routing.csv` `depth.csv` and `holdout.csv` under `blades/.work/audit/`. The main gain file records both matched and unadjusted measurements. The two routing files cover the follow-up only. These are diagnostic results and do not weaken the existing regression thresholds.
