# Blades reference workspace

[Investigation status](spec/12-implementation-plan.md#investigation-status) · [PCB and calibration audit](tests/calibration.md) · [Component and DSP comparison](tests/refinement.md) · [Rack implementation and tests](tests/README.md) · [DSP validation results](tests/validation.md) · [Modulation and sensitivity](tests/modulation.md) · [Engineering specification](spec/README.md) · [Blades panel and widget layout](panel/README.md)

[TI amplifier comparisons](spice/README.md#board-component-comparisons) · [Folder calibration](spice/README.md#folder-diodes) · [V2164 sensitivity](spice/README.md#v2164-current-and-frequency-tests) · [Transistor model and fixture](spice/README.md#v2164-fixture-and-transistor-experiment)

[SPICE baseline and reproduction instructions](spice/README.md) · [Corrected Zener model](spice/README.md#corrected-zener-comparison) · [Vendor Zener comparison](spice/README.md#optional-vendor-zener-comparison) · [Drive transfer curves](reference/drive.svg)

Run `python3 blades/analysis/drive.py` from the repository root with NumPy and ngspice installed. The regression checks run offline using only the tracked files.

## Optional local reference library

The local document links below and in the SPICE notes work after setup. From the repository root, use Python 3.9 or later with Beautiful Soup 4 (`beautifulsoup4`) and curl installed.

```sh
git submodule update --init eurorack
python3 blades/fetch_references.py
```

The script copies the hardware files from the pinned submodule and downloads the documentation and vendor datasheets. Existing files are preserved. The three library directories are ignored by Git. Online documents may change over time.

The [source checksums](reference/sources.sha256) identify the exact schematic, quick-start guide, datasheets and hardware files used for the validation baseline. After fetching, run the following from the repository root.

```sh
(cd blades && sha256sum -c reference/sources.sha256)
```

If a checksum differs, compare revisions before updating the baseline. The offline HTML pages are generated locally and excluded from this check. The [drive script](analysis/drive.py) separately verifies the vendor Zener model.

Start with the [six-sheet schematic](docs/blades_v40.pdf), [bill of materials](hardware_design/Blades.xlsx) and [full manual](docs/manual.html). The schematic uses drawn lettering, so use zoom for component labels. The workbook identifies the assembly as v4.0a.

## Mutable Instruments documentation

The HTML files are offline reading copies with local images and simplified styling. The PDFs are original downloads.

| Local file | Source |
| --- | --- |
| [Schematic](docs/blades_v40.pdf) | [Open source page](https://pichenettes.github.io/mutable-instruments-documentation/modules/blades/open_source/) |
| [Printed quick-start guide](docs/blades_quickstart.pdf) | [Original PDF](https://pichenettes.github.io/mutable-instruments-documentation/modules/blades/downloads/blades_quickstart.pdf) |
| [Manual and diagrams](docs/manual.html) | [Online manual](https://pichenettes.github.io/mutable-instruments-documentation/modules/blades/manual/) |
| [Specifications](docs/index.html) | [Module overview](https://pichenettes.github.io/mutable-instruments-documentation/modules/blades/) |
| [Photos and description](docs/original_blurb.html) | [Original blurb](https://pichenettes.github.io/mutable-instruments-documentation/modules/blades/original_blurb/) |

[Hardware design files](hardware_design/) come from the eurorack submodule at [8286830](https://github.com/pichenettes/eurorack/tree/82868308adc016b5fb9ca1acd2ed5cb698fac4cc/blades/hardware_design). They include the binary EAGLE schematic and board, panel artwork, mechanical drawing and parts list.

## Component references

- [V2164M/D quad VCA](datasheets/v2164.pdf) from [Electric Druid](https://electricdruid.net/wp-content/uploads/2015/07/V2164.pdf). Poppler warns about the PDF layer configuration. All ten pages rendered successfully.
- [OPA1678 and OPA1679](datasheets/opa167x.pdf) from [Texas Instruments](https://www.ti.com/lit/ds/symlink/opa1679.pdf)
- [TL074](datasheets/tl074.pdf) from [Texas Instruments](https://www.ti.com/lit/ds/symlink/tl074.pdf)
- [LM4040](datasheets/lm4040.pdf) from [Texas Instruments](https://www.ti.com/lit/ds/symlink/lm4040.pdf)

No separate factory calibration procedure was found. Keep any inferred trimmer settings distinct from measured values.

## Attribution

Émilie Gillet designed the original Blades hardware. The [upstream hardware license](https://github.com/pichenettes/eurorack/blob/82868308adc016b5fb9ca1acd2ed5cb698fac4cc/README.md#license) is [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). The [drive circuit transcription](spice/subcircuits/drive.lib) adapts schematic sheet 1 for ngspice under the same license. It substitutes behavioral device models and omits protection, indication and downstream circuitry. See the [model notes](spice/README.md) for assumptions.
