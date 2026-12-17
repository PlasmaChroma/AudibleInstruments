// Run from blades/panel. See README.md for the standalone build command.
#include <cstdio>
#define NANOSVG_IMPLEMENTATION
#include <nanosvg.h>
#define NANOSVGRAST_IMPLEMENTATION
#include <nanosvgrast.h>
#include <png.h>
#include <cmath>
#include <fstream>
#include <iostream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

using Image = std::unique_ptr<NSVGimage, decltype(&nsvgDelete)>;
constexpr float dpi = 75.f;
constexpr float pxPerMm = dpi / 25.4f;
constexpr float zoom = 3.f;

Image load(const std::string& path) {
    Image svg(nsvgParseFromFile(path.c_str(), "px", dpi), nsvgDelete);
    if (!svg || !svg->shapes)
        throw std::runtime_error("Could not parse " + path);
    return svg;
}

int main(int argc, char** argv) {
    if (argc != 3) {
        std::cerr << "Usage: preview ComponentLibrary-directory output.png\n";
        return 1;
    }
    auto panel = load("../../res/Blades.svg");
    const int width = std::lround(panel->width * zoom);
    const int height = std::lround(panel->height * zoom);
    if (width != 810 || height != 1138)
        throw std::runtime_error("Unexpected panel dimensions");
    int count = 0;
    for (auto s = panel->shapes; s; s = s->next) {
        ++count;
        if (!s->paths || s->bounds[0] < -.01 || s->bounds[1] < -.01 ||
            s->bounds[2] > panel->width + .01 || s->bounds[3] > panel->height + .01)
            throw std::runtime_error("Out-of-bounds or empty panel shape " + std::to_string(count));
    }
    std::cout << count << " shapes, " << panel->width << " x " << panel->height << " Rack px\n";
    std::unique_ptr<NSVGrasterizer, decltype(&nsvgDeleteRasterizer)> raster(
        nsvgCreateRasterizer(), nsvgDeleteRasterizer);
    std::vector<unsigned char> pixels(width * height * 4);
    nsvgRasterize(raster.get(), panel.get(), 0, 0, zoom, pixels.data(), width, height, width * 4);
    std::ifstream csv("components.csv");
    std::string row;
    std::getline(csv, row);
    int parts = 0;
    while (std::getline(csv, row)) {
        std::istringstream line(row);
        std::string kind, name, widget, x, y;
        std::getline(line, kind, ',');
        std::getline(line, name, ',');
        std::getline(line, widget, ',');
        std::getline(line, x, ',');
        std::getline(line, y);
        auto overlay = [&](Image svg) {
            int w = std::ceil(svg->width * zoom), h = std::ceil(svg->height * zoom);
            int left = std::lround(std::stof(x) * pxPerMm * zoom - w / 2.f);
            int top = std::lround(std::stof(y) * pxPerMm * zoom - h / 2.f);
            if (left < 0 || left + w > width || top < 0 || top + h > height)
                throw std::runtime_error("Out-of-bounds widget " + name);
            std::vector<unsigned char> layer(w * h * 4);
            nsvgRasterize(raster.get(), svg.get(), 0, 0, zoom, layer.data(), w, h, w * 4);
            for (int j = 0; j < h; ++j) {
                for (int i = 0; i < w; ++i) {
                    auto src = &layer[4 * (j * w + i)];
                    auto dst = &pixels[4 * ((top + j) * width + left + i)];
                    for (int k = 0; k < 3; ++k)
                        dst[k] = (src[k] * src[3] + dst[k] * (255 - src[3]) + 127) / 255;
                }
            }
        };
        auto draw = [&](const std::string& file) {
            overlay(load(std::string(argv[1]) + "/" + file + ".svg"));
        };
        auto light = [&](int mm, const std::string& color) {
            // Rack draws the illuminated disk behind the transparent lens.
            std::string size = std::to_string(mm) + "mm";
            std::string disk = "<svg width='" + size + "' height='" + size +
                "' viewBox='0 0 10 10'><circle cx='5' cy='5' r='4.95' fill='" +
                color + "' stroke='#555555' stroke-width='.4'/></svg>";
            overlay(Image(nsvgParse(disk.data(), "px", dpi), nsvgDelete));
            draw(mm == 3 ? "MediumLight" : "LargeLight");
        };
        if (widget.find("Rogan") == 0) {
            draw(widget.substr(0, 8) + "_bg");
            draw(widget);
            draw(widget + "_fg");
        } else if (widget == "Trimpot") {
            draw("Trimpot_bg");
            draw(widget);
        } else if (kind == "input" || kind == "output") {
            draw("PJ301M");
        } else if (name == "shift") {
            draw("VCVButton_0");
            light(5, "#bade79");
        } else if (kind == "light") {
            light(3, name == "level1" ? "#ff87a2" : "#7de2cd");
        } else {
            draw(widget);
        }
        ++parts;
    }
    if (parts != 39)
        throw std::runtime_error("Expected 39 placements");
    png_image output{};
    output.version = PNG_IMAGE_VERSION;
    output.width = width;
    output.height = height;
    output.format = PNG_FORMAT_RGBA;
    if (!png_image_write_to_file(&output, argv[2], 0, pixels.data(), 0, nullptr))
        throw std::runtime_error(output.message);
}
