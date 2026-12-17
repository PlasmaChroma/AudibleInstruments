# Blades faceplate

[Blades.svg](../../res/Blades.svg) is the static 18 HP panel. The [placement table](components.csv) supplies the centers of the 39 separate Rack widgets in millimetres from the top left. The CSV key is the combination of kind and name. Use the centered Rack constructors with `mm2px(Vec(x_mm, y_mm))`.

The artboard is 91.44 × 128.5 mm, matching the nominal 18 HP width and the height convention in RipplesV2. At Rack's 75 dpi the SVG measures 270 × 379.43 px. The preview uses the SVG bounds. The Rack grid height rounds separately to 380 px.

## Panel construction

- Adapted from Émilie Gillet's [Blades panel drawing](https://github.com/pichenettes/eurorack/tree/82868308adc016b5fb9ca1acd2ed5cb698fac4cc/blades/hardware_design/panel) under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). The drawing is centered on the Rack width. The red cutouts were used to measure centers and removed. The top ornament is trimmed at the edges.
- The header uses outlines from the [printed quick-start guide](https://pichenettes.github.io/mutable-instruments-documentation/modules/blades/downloads/blades_quickstart.pdf), with the subtitle set in lowercase. The footer uses the singing bird and Unmuted Instruments lettering from [Shelves](../../res/Shelves.svg). The background, labels and accent colors follow the repository panels. Review artwork permissions before distribution.
- Keep the panel self-contained. Use path outlines, solid hex colors, a background rectangle and simple group transforms. Do not introduce live text, fonts, stylesheets, linked symbols, masks, filters, clip paths, hidden placement layers or embedded images. Verify edits with the SDK parser.
- The control choices are proposed Rack equivalents. Use Rogan3PSWhite for cutoff, Rogan2PSWhite for the other large controls, and Trimpot for drive response and attenuverters. SHIFT is a latching button with an integral green light. Each RGB indicator uses three adjacent light IDs for pink or mint. The two indicator centers, four screws, 17 controls, 13 inputs and three outputs come from the drawing.

## Standalone check

From blades/panel, adjust the two sibling paths for the installed SDK and Rack application. Requires C++17 and libpng development headers.

```sh
mkdir -p ../.work
g++ -std=c++17 -I../../../Rack-SDK/dep/include preview.cpp -lpng -o ../.work/preview
../.work/preview ../../../Rack/Rack2Pro/res/ComponentLibrary ../.work/assembled.png
```

The tool parses the base using the SDK's NanoSVG headers, checks dimensions and bounds and composites the installed Rack component layers at 3×. The current base contains 377 visible shapes. The [local preview](../.work/assembled.png) shows all pointers at noon and illustrative light colors. Host shadows, light halos and live behavior require an actual Rack widget. Component artwork and generated previews stay local.
