// Coherent MAIN test for analysis/spectral.py. Emit the last 100 ms only.
#include "../../src/Blades/engine.hpp"
#include <cstdio>
#include <cstdlib>

int main(int argc, char** argv) {
	if (argc != 5)
		return 1;
	int rate = std::atoi(argv[1]);
	int mode = std::atoi(argv[2]);
	double peak = std::atof(argv[3]);
	bool fold = std::atoi(argv[4]);
	blades::Engine engine;
	engine.init(rate, mode == 1 ? blades::Quality::Balanced :
		mode == 2 ? blades::Quality::Economy : blades::Quality::High);
	blades::Frame frame;
	frame.ch[1].pitch = std::log2(1000.);
	frame.ch[1].resonance = .45;
	auto& ch = frame.ch[0];
	ch.pitch = std::log2(18000.);
	ch.drive = fold ? 1. : .43;
	ch.fold = fold;
	ch.resonance = .2;
	for (int i = 0; i < rate/5; ++i) {
		ch.audio = peak * std::sin(2. * M_PI * 3070. * i / rate);
		auto out = mode == 3 ? engine.render<blades::Conversion::Native>(frame) : engine.process(frame);
		if (i >= rate/10 && std::fwrite(&out.main, sizeof(double), 1, stdout) != 1)
			return 2;
	}
	return 0;
}
