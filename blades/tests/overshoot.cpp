// Compiled against a temporary copy of engine.hpp with a pre-decimation tap.
#include <cstdio>
#include <cstdlib>
#include <cmath>
static double internal[3][3];
static int tick;
static void capture(double a, double b, double main) {
	internal[tick][0] = a;
	internal[tick][1] = b;
	internal[tick++][2] = main;
}
#include "tapped.hpp"

int main(int argc, char** argv) {
	if (argc != 3)
		return 1;
	const int rate = std::atoi(argv[1]), voice = std::atoi(argv[2]);
	blades::Engine engine;
	engine.init(rate);
	blades::Frame f;
	f.shift = f.patched = true;
	f.routing = 1.;
	for (int i = 0; i < 8192; ++i) {
		auto v = [&](int k) { return 10.f * std::sin(.014f * k * i + voice); };
		for (int j = 0; j < 2; ++j) {
			auto& ch = f.ch[j];
			ch.audio = v(1+j);
			ch.pitch = std::log2(18000.f) + v(3+j) + blades::fmAmount(1)*v(5+j);
			ch.drive = ch.fold = ch.mode = 1.;
			ch.driveCV = v(9+j);
			ch.resonance = blades::resonancePort(1, v(7+j));
			ch.modeCV = v(11+j);
		}
		f.routingCV = v(13);
		tick = 0;
		auto y = engine.process(f);
		if (tick != 3)
			return 2;
		std::fwrite(internal, sizeof(double), 9, stdout);
		double ports[] = {y.out[0], y.out[1], y.main};
		std::fwrite(ports, sizeof(double), 3, stdout);
	}
}
