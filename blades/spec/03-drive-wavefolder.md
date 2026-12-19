# 3. Drive and wavefolder

## Circuit and derivation

Sheet 1 uses J3, R182/R22, R17/R11, R21, IC4A and IC2B to set the gain of IC4D. With the servo in regulation, the unpatched tip sees 5 × 100 / (120 + 100) ≈ 2.27 V. The manual rounds this to 2 V. A patched 0 V must disconnect the normal. Retain the loading on the pot and the 5.1 kΩ divider at the control port. Use J9 and J16 for the second channel and verify the mirrored sheet before sharing code.

For a small audio signal x, IC2C produces approximately −A x from the equal 30 kΩ input and feedback resistors. D4/D5 and C12 change this at higher current and frequency. For each subsequent ideal op-amp with input u and diode-limited noninverting node p, the output is (1 + r)p − r u. IC6B has r = 0.30 and IC6A has r = 1. Solve p from the 100 kΩ feed and antiparallel diodes. Preserve both stages.

R80 grounds its wiper. Let f be the lower segment's fraction of 10 kΩ. With ideal sources and negligible C6, the output is

```
U = clip × (62k || 10k(1−f)) / (30k + (62k || 10k(1−f)))
L = stage2 × (5.1k || 10k f) / (5.1k + (5.1k || 10k f))
IN_1 = −200k × (U / 62k + L / 5.1k)
```

Here || means parallel resistance. Verify the electrical endpoints before choosing a mechanical audio taper. Compare the indicator branch and second-channel normal load separately.

## Simulated anchors

Use [corrected checkpoints](../reference/corrected-zener/) for absolute comparisons with the local model available. At +5 V DC, full drive and fold, IC2A is +5.943 V. Small-signal gain near 43% drive in clip mode is 0.9902. The [portable baseline](../reference/) and [uncorrected comparison](../reference/vendor-zener/) have different limiting curves. Keep them separately identified.

Sweep drive, electrical fold fraction, patched CV and DC offset. Check positive and negative turns, slopes, peak levels, symmetry, harmonics and response to a CV step. Include input levels below the first turn and above the clipping knee. Test idle-to-signal recovery after negative CV.
