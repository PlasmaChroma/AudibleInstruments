// Compiled against temporary engine variants by analysis/candidates.py.
#include "Blades/engine.hpp"
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <vector>

int main(int argc, char** argv) {
	if (argc != 4)
		return 1;
	const int rate = std::atoi(argv[1]), patch = std::atoi(argv[3]);
	blades::Engine engine;
	engine.init(rate, static_cast<blades::Quality>(std::atoi(argv[2])));
	const int count = rate/5;
	std::vector<blades::Frame> input(count);
	std::vector<double> output(count), drive(count);
	for (int n = 0; n < count; ++n) {
		double t = 2.*std::acos(-1.)*n/rate;
		auto& f = input[n];
		auto& a = f.ch[0];
		a.audio = 5.*std::sin(1000*t);
		a.drive = a.fold = 1.;
		a.pitch = std::log2(8000.);
		a.resonance = .45;
		f.ch[1].pitch = 11.;
		f.routing = .5;
		if (patch == 1)
			a.audio = 2.5*(std::sin(4000*t)+std::sin(5000*t));
		if (patch == 2)
			a.driveCV = 3.+2.*std::sin(3000*t);
		if (patch == 6)
			a.driveCV = 3.+2.*std::sin(2500*t);
		if (patch == 3 || patch == 4) {
			a.audio = 0.;
			a.pitch = std::log2(18000.);
			a.resonance = patch == 3 ? .840 : .9;
			a.mode = .5;
		}
		if (patch == 5) {
			for (auto& c : f.ch) {
				c.pitch = 11.+2.*std::sin(723*t);
				c.resonance = .54+.3*std::sin(231*t);
				c.driveCV = 3.+2.*std::sin(567*t);
				c.mode = .5+.4*std::sin(951*t);
			}
		}
	}
	const auto start = std::chrono::steady_clock::now();
	for (int n = 0; n < count; ++n) {
		output[n] = engine.process(input[n]).out[0];
		drive[n] = engine.driven[0];
	}
	const double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
	std::fwrite(&seconds, sizeof(double), 1, stdout);
	std::fwrite(output.data(), sizeof(double), count, stdout);
	std::fwrite(drive.data(), sizeof(double), count, stdout);
}
