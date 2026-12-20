// Render a deterministic Rack trace for comparison across plugin builds.
#include "../../src/plugin.hpp"
#include <cmath>
#include <cstdio>
#include <memory>
#ifdef __SSE__
#include <xmmintrin.h>
#endif

int main(int argc, char**) {
#ifdef __SSE__
	_mm_setcsr(_mm_getcsr() | 0x8040);
#endif
	double peak = 0.;
	for (float rate : {44100.f, 48000.f, 88200.f, 96000.f, 192000.f, 8000.f}) {
		for (auto quality : {"high", "balanced", "economy"}) {
			std::unique_ptr<engine::Module> m(modelBlades->createModule());
			// Send equivalent CV on separate cables to force independent
			// control histories in the reference instance.
			std::unique_ptr<engine::Module> ref(modelBlades->createModule());
			engine::Module::ProcessArgs args{rate, 1.f/rate, 0};
			auto select = [&](const char* name) {
				json_t* data = json_pack("{s:s}", "quality", name);
				m->dataFromJson(data);
				ref->dataFromJson(data);
				json_decref(data);
			};
			select(quality);
			for (auto& out : m->outputs)
				out.channels = 1;
			for (auto& out : ref->outputs)
				out.channels = 1;
			for (int n = 0; n < 4096; ++n, ++args.frame) {
				int count = n < 512 ? 6 : n < 912 ? 16 : n < 1200 ? 3 : 12;
				bool tuning = (n >= 280 && n < 600) || (n >= 1461 && n < 1833);
				bool split = (n >= 790 && n < 1070) || (n >= 1630 && n < 2530);
				if (n == 2800)
					select("economy");
				if (n == 3500)
					select("high");
				for (int i = 0; i < 16; ++i) {
					auto* q = m->paramQuantities[i];
					float t = .5f + .49f*std::sin(.003f*(i+1)*n);
					m->params[i].setValue(q->minValue + t*(q->maxValue - q->minValue));
				}
				m->params[16].setValue((n/417)%2);
				for (int i = 0; i < 17; ++i)
					ref->params[i].setValue(m->params[i].getValue());
				for (int i = 0; i < 13; ++i) {
					auto& in = m->inputs[i];
					int width = (split || (tuning && i < 8)) ? (i%2 ? count : 2) : 1;
					if (i == 0)
						width = count;
					if (i == 1)
						width = (n/331)%3 == 0 ? 0 : count-1;
					in.setChannels(width);
					in.channels = width;
					for (int c = 0; c < width; ++c)
						in.setVoltage((i < 2 ? 8.f : 2.f)*std::sin(.015f*(i+1)*n + .37f*c), c);
					auto& other = ref->inputs[i];
					other.setChannels(i < 2 ? width : count);
					other.channels = i < 2 ? width : count;
					for (int c = 0; c < other.channels; ++c)
						other.setVoltage(in.getPolyVoltage(c), c);
				}
				m->process(args);
				ref->process(args);
				for (int port = 0; port < 3; ++port) {
					auto& out = m->outputs[port];
					if (out.getChannels() != count)
						return 1;
					for (int i = 0; i < count; ++i) {
						float v = out.getVoltage(i);
						if (!std::isfinite(v) || std::abs(v) > 12.f)
							return 2;
						double expected = ref->outputs[port].getVoltage(i);
						if (!std::isfinite(expected))
							return 3;
						peak = std::max(peak, std::abs(v - expected));
						if (argc > 1)
							std::fwrite(&v, sizeof(v), 1, stdout);
					}
				}
			}
		}
	}
	std::fprintf(stderr, "Maximum polyphonic difference %.9g V\n", peak);
	return peak > 1e-4;
}
