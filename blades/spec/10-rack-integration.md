# 10. Rack integration

## Proposed host behavior

Use the documented 18 HP layout, [panel sources](../hardware_design/panel/) and [control map](08-control-voltage.md). Confirm panel coordinates against board positions. Provide two each of frequency, resonance, drive, drive response and mode, four channel CV attenuverters, a shared routing knob and attenuverter, and an illuminated coupling switch. Include the two drive indicators. Use distinct channel labels, units, tooltips and continuous parameter automation.

Expose 13 inputs and three outputs. Read connection flags separately from voltage. Preserve the normal of each unpatched input including drive and the inter-filter path. Do not apply an audio high-pass or a generic ±5 V clamp. Model indicator response from the drive signal without changing the audio path.

For an initial polyphonic implementation follow the repository's 16-voice pattern. Use the maximum connected channel count with a minimum of one, broadcast mono sources and isolate state per voice. Test mixed channel counts, channel removal, repatching and reset. Polyphony is a host feature. Store coupling and controls in patches. Initialize filter state deterministically on reset and handle sample-rate changes without invalid coefficients.

## Port protection

During active processing, clamp each audio and CV input independently to
±12 V before applying attenuation, summing or interpolation. Replace NaN
and infinite samples with zero. Preserve jack connection state, so a bad
sample on a patched jack cannot enable its normal. Apply the same guard
to OUT 1, OUT 2 and MAIN after resampling and the quality fade.

This is a software boundary. The engine retains its own nonlinearities
and headroom. Hard clipping can add harmonics to peaks beyond the limit.
Rack bypass still routes inputs directly. Standalone engine tests can
apply larger voltages to exercise recovery.

## Integration boundary

Validate the standalone engine first. Keep experimental assets, models and results under blades/. The approved [base panel](../../res/Blades.svg) uses the [widget layout](../panel/components.csv). Registration, module name, bypass policy, default patch and distribution packaging are separate integration decisions. Preserve source attribution when adapting repository code. Exclude local downloads and simulation tools from the plugin.
