// Standalone Linux Rack SDK host. No GUI, audio driver or cable scheduling.
#include <context.hpp>
#include <engine/Engine.hpp>
#include <engine/Module.hpp>
#include <plugin/Model.hpp>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <memory>
#include <stdexcept>
#include <vector>
#ifdef __SSE__
#include <xmmintrin.h>
#endif

using namespace rack;
extern plugin::Model *modelBlades, *modelShelves, *modelRipplesV2;

struct Patch {
	const char* name;
	plugin::Model* model;
	int audio, pitch;
	bool economy;
	const char* quality;
};

int main(int argc, char** argv) {
	bool mono = argc == 2 && std::strcmp(argv[1], "--mono") == 0;
	bool poly = argc == 2 && std::strcmp(argv[1], "--poly") == 0;
	bool quality = poly || (argc == 2 && std::strcmp(argv[1], "--quality") == 0);
	if (argc != 1 && !mono && !quality)
		return 1;
#ifdef __SSE__
	_mm_setcsr(_mm_getcsr() | 0x8040);
#endif
	Context ctx;
	contextSet(&ctx);
	ctx.engine = new engine::Engine;
	const Patch patches[] = {
		{"Blades", modelBlades, 0, 2, false, nullptr},
		{"High", modelBlades, 0, 2, false, "high"},
		{"Balanced", modelBlades, 0, 2, false, "balanced"},
		{"Economy", modelBlades, 0, 2, false, "economy"},
		{"RipplesV2", modelRipplesV2, 0, 4, false, nullptr},
		{"RipplesTPT", modelRipplesV2, 0, 4, true, nullptr},
		{"Shelves", modelShelves, 12, 10, false, nullptr},
	};
	float wave[4096];
	for (int i = 0; i < 4096; ++i)
		wave[i] = std::sin(2*M_PI*i/4096);
	std::puts("module,rate,patch,voices,median_pct,min_pct,max_pct");
	for (int rate : {48000, 96000}) {
		ctx.engine->setSampleRate(rate);
		if (ctx.engine->getSampleRate() != rate)
			throw std::runtime_error("Wrong engine rate");
		for (int mode = 0; mode < (poly ? 5 : 3); ++mode) for (int voices : {1, 4, 8, 16}) for (auto p : patches) {
			if (poly && (voices == 8 || (voices == 1 && mode >= 3)))
				continue;
			if (quality != (p.quality != nullptr))
				continue;
			if (mono && (voices != 1 || p.model != modelBlades))
				continue;
			if (mode == 2 && p.model != modelBlades)
				continue;
			std::unique_ptr<engine::Module> m(p.model->createModule());
			if (p.quality) {
				auto j = json_pack("{s:s}", "quality", p.quality);
				m->dataFromJson(j);
				json_decref(j);
			}
			if (p.economy) {
				auto j = json_pack("{s:s}", "filterModel", "economy-tpt");
				m->dataFromJson(j);
				json_decref(j);
			}
			engine::Module::ProcessArgs args{float(rate), 1.f/rate, 0};
			for (auto& port : m->outputs)
				port.channels = 1;
			m->inputs[p.audio].channels = voices;
			if (mode) {
				m->inputs[p.pitch].channels = mode == 3 ? voices : 1;
				if (p.model == modelBlades)
					m->inputs[3].channels = 1;
			}
			if (mode == 2 || mode == 4) {
				for (int k = 2; k < 13; ++k)
					m->inputs[k].channels = mode == 4 ? voices : 1;
				for (int k : {10, 11, 12, 13, 15})
					m->params[k].setValue(.75f);
			}
			auto run = [&](int n) {
				for (; n > 0; --n, ++args.frame) {
					int i = args.frame & 4095;
					for (int c = 0; c < voices; ++c)
						m->inputs[p.audio].setVoltage(5*wave[(i*37+c*239)&4095], c);
					if (mode == 1 || mode == 3) {
						float v = 2*wave[(i*7)&4095];
						for (int c = 0; c < (mode == 3 ? voices : 1); ++c)
							m->inputs[p.pitch].setVoltage(v + .03f*c, c);
						if (p.model == modelBlades)
							m->inputs[3].setVoltage(v);
					}
					if (mode == 2 || mode == 4)
						for (int k = 2; k < 13; ++k)
							for (int c = 0; c < (mode == 4 ? voices : 1); ++c)
								m->inputs[k].setVoltage(2*wave[(i*(k*3+1)+c*137)&4095], c);
					m->process(args);
				}
			};
			run(4096);
			int count = std::max(8192, 65536/voices);
			std::vector<double> times(5);
			for (double& t : times) {
				auto start = std::chrono::steady_clock::now();
				run(count);
				t = std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count()*rate*100/count;
				for (auto& port : m->outputs)
					if (port.getChannels() != voices || !std::isfinite(port.getVoltage(voices-1)))
						throw std::runtime_error("Invalid output");
			}
			std::sort(times.begin(), times.end());
			std::printf("%s,%d,%s,%d,%.3f,%.3f,%.3f\n", p.name, rate,
				mode == 0 ? "default" : mode == 1 ? "pitch" : mode == 2 ? "all" :
				mode == 3 ? "poly-pitch" : "poly-all", voices, times[2], times[0], times[4]);
			std::fflush(stdout);
		}
	}
}
