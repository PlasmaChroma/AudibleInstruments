// Offline probe for analysis/fold_alias.py, built against a temporary engine.
#include "engine.hpp"
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <vector>

int main(int argc, char** argv) {
	if (argc != 9)
		return 1;
	const int rate = std::atoi(argv[1]), mode = std::atoi(argv[2]);
	const double peak = std::atof(argv[3]), hz = std::atof(argv[4]);
	const double fold = std::atof(argv[5]), route = std::atof(argv[6]);
	const int reps = std::atoi(argv[7]);
	const double cutoff = std::atof(argv[8]);
	blades::Engine e;
	e.init(rate, mode == 1 ? blades::Quality::Balanced :
		mode == 2 ? blades::Quality::Economy : blades::Quality::High);
	blades::Frame frame;
	frame.routing = route;
	frame.ch[1].pitch = std::log2(1000.);
	frame.ch[1].resonance = .45;
	auto& ch = frame.ch[0];
	ch.pitch = std::log2(cutoff);
	ch.drive = 1.;
	ch.fold = fold;
	ch.resonance = .2;
	std::vector<double> input(rate/5), output(rate/10);
	for (size_t i = 0; i < input.size(); ++i)
		input[i] = peak * std::sin(2.*M_PI*hz*i/rate);
	if (reps) {
		double sum = 0.;
		for (int r = 0; r <= reps; ++r) {
			auto start = std::chrono::steady_clock::now();
			for (double x : input) {
				ch.audio = x;
				auto a = e.process(frame);
				sum += a.main + a.out[0] + a.out[1] + a.level[0] + a.level[1];
			}
			double ns = std::chrono::duration<double,std::nano>(std::chrono::steady_clock::now()-start).count();
			if (r)
				std::printf("%.4f\n", ns/input.size());
		}
		return !std::isfinite(sum);
	}
	std::vector<double> drive(int(e.rate)/10);
	for (int i = 0; i < rate/5; ++i) {
		ch.audio = input[i];
		if (i == rate/10)
			blades::capture = drive.data();
		auto a = mode == 3 ? e.render<blades::Conversion::Native>(frame) : e.process(frame);
		if (i >= rate/10)
			output[i-rate/10] = a.main;
	}
	if (blades::capture != drive.data()+drive.size())
		return 2;
	std::fwrite(output.data(),sizeof(double),output.size(),stdout);
	std::fwrite(drive.data(),sizeof(double),drive.size(),stdout);
}
