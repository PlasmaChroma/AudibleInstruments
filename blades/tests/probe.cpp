// Binary measurement interface for analysis/validate.py. No Rack host required.
#include "../../src/Blades/engine.hpp"
#include <cstdio>
#include <cstdlib>

int main(int argc, char** argv) {
	if (argc != 3)
		return 1;
	double rate = std::atof(argv[1]);
	int factor = std::atoi(argv[2]);
	blades::Engine engine;
	engine.init(rate);
	blades::Filter filter;
	// Extended frames append channel 1 drive, mode and routing CV.
	const int width = factor == -3 ? 18 : 15;
	double sample[18];
	while (std::fread(sample, sizeof(double), width, stdin) == size_t(width)) {
		blades::Frame frame;
		for (int i = 0; i < 2; ++i) {
			auto& ch = frame.ch[i];
			const double* in = sample + i * 6;
			ch.audio = in[0];
			ch.pitch = std::log2(in[1]);
			ch.resonance = in[2];
			ch.mode = in[3];
			ch.drive = in[4];
			ch.fold = in[5];
		}
		frame.routing = sample[12];
		frame.patched = sample[13] != 0;
		frame.shift = sample[14] != 0;
		const auto& ch = frame.ch[0];
		if (factor == -2) {
			blades::Morph m(ch.mode, sample[6]);
			blades::Routing r(frame.routing, sample[6]);
			double weights[] = {-m.low * 120/62, m.band * 120/62, -m.high * 120/62,
				(1-r.series)*30/31, r.series*30/31, 0., 0., 1-r.mix, r.mix,
				blades::resonancePort(ch.resonance, sample[6])};
			std::fwrite(weights, sizeof(double), 10, stdout);
		}
		else if (factor == 0 || factor == -3) {
			if (factor == -3) {
				frame.ch[0].driveCV = sample[15];
				frame.ch[0].modeCV = sample[16];
				frame.routingCV = sample[17];
			}
			auto out = engine.process(frame);
			double ports[] = {out.out[0], out.out[1], out.main};
			std::fwrite(ports, sizeof(double), 3, stdout);
		}
		else if (factor == -1) {
			blades::Drive drive;
			drive.set(ch.drive, ch.fold, sample[6]);
			double out = drive.process(ch.audio);
			std::fwrite(&out, sizeof(double), 1, stdout);
		}
#ifndef BLADES_MODULATION_ONLY
		else {
			filter.set(sample[1], ch.resonance, ch.mode, rate * factor);
			double values[3];
			for (int j = 0; j < factor; ++j) {
				values[0] = filter.process(ch.audio);
				values[1] = filter.meanBP;
				values[2] = filter.meanLP;
			}
			std::fwrite(values, sizeof(double), 3, stdout);
		}
#endif
	}
	return std::ferror(stdin) || std::ferror(stdout);
}
