// Compile from the repository root. Run with blades/reference/corrected-zener available.
#include "../../src/Blades/engine.hpp"
#include <cassert>
#include <complex>
#include <fstream>
#include <iostream>


using namespace blades;

void driveTests() {
	struct Case { const char* name; double knob, fold, cv; };
	const double normal = 5. / 2.2;
	for (auto test : {Case{"clip", 1, 0, normal}, {"fold", 1, 1, normal}, {"blend", 1, .1, normal},
			{"near_unity", .43, 0, normal}, {"minimum", 0, 0, normal},
			{"patched_zero", 0, 0, 0}, {"patched_2v", 0, 0, 2}}) {
		Drive drive;
		drive.set(test.knob, test.fold, test.cv);
		std::ifstream file(std::string("blades/reference/corrected-zener/") + test.name + ".csv");
		std::string row;
		std::getline(file, row);
		int count = 0;
		double error = 0.;
		while (std::getline(file, row)) {
			double x = std::stod(row);
			double y = std::stod(row.substr(row.rfind(',') + 1));
			error = std::max(error, std::abs(drive.process(x) - y));
			++count;
		}
		std::cout << test.name << " max DC error " << error << " V" << std::endl;
		assert(count == 201 && error < .01);
	}
}

void oscillator(double rate, double target) {
	Engine e;
	e.init(rate);
	Frame f;
	f.patched = true;
	f.shift = true;
	f.ch[0].pitch = std::log2(target);
	f.ch[1].pitch = .5 * std::log2(8. * 18000.) + 1.;
	for (auto& ch : f.ch) {
		ch.resonance = 1.;
		ch.mode = .5;
	}
	double first[2] = {}, last[2] = {}, peak[2] = {}, prev[2] = {};
	int crossings[2] = {};
	for (int n = 0; n < rate; ++n) {
		auto y = e.process(f);
		for (int i = 0; i < 2; ++i) {
			double v = y.out[i];
			assert(std::isfinite(v));
			if (n > rate * .6) {
				peak[i] = std::max(peak[i], std::abs(v));
				if (prev[i] < 0. && v >= 0.) {
					last[i] = n - v / (v - prev[i]);
					if (!crossings[i]++)
						first[i] = last[i];
				}
			}
			prev[i] = v;
		}
	}
	for (int i = 0; i < 2; ++i) {
		double hz = rate * (crossings[i] - 1) / (last[i] - first[i]);
		std::cout << rate << " Hz host, oscillator " << i+1 << ": " << hz << " Hz, " << peak[i] << " V" << std::endl;
		assert(peak[i] > 1. && peak[i] < 12.);
		assert(std::abs(1200. * std::log2(hz / (target * (i + 1)))) < 5.);
	}
}

Output dc(double routing, bool patched, double mode) {
	Engine e;
	e.init(48000);
	Frame f;
	f.ch[0].audio = .5;
	f.ch[0].mode = mode;
	f.ch[1].mode = mode;
	f.ch[0].pitch = f.ch[1].pitch = 10.;
	f.routing = routing;
	f.patched = patched;
	Output out;
	for (int n = 0; n < 4096; ++n)
		out = e.process(f);
	return out;
}

void routingTests() {
	auto single = dc(0, false, 0);
	auto parallel = dc(.5, false, 0);
	auto series = dc(1, false, 0);
	auto patched = dc(1, true, 0);
	std::cout << "DC single, parallel, series: " << single.main << " " << parallel.main << " " << series.main << std::endl;
	assert(single.main > .9 && single.main < 1.);
	assert(std::abs(single.main - single.out[0]) < 1e-6);
	assert(std::abs(parallel.main - .5 * (parallel.out[0] + parallel.out[1])) < 1e-6);
	assert(parallel.out[1] > .85 && parallel.out[1] < single.out[0]);
	assert(series.main > 1.6 && std::abs(series.main - series.out[1]) < 1e-6);
	assert(patched.main == 0 && patched.out[0] == single.out[0]);
	assert(std::abs(dc(0, false, .5).main) < .001);
	assert(std::abs(dc(0, false, 1).main) < .001);
}

// Complex response of the linearized filter in spec/04-filter-core.md.
// Use coherent bins and the bilinear frequency mapping at the internal rate.
void responseTests() {
	using Complex = std::complex<double>;
	const double rate = 144000., pi = std::acos(-1.);
	for (double mode : {0., .25, .5, .75, 1.}) {
		for (double hz : {250., 1000., 4000.}) {
			Filter filter;
			filter.set(1000., .45, mode, rate);
			Complex measured{};
			for (int n = 0; n < 1152 * 4; ++n) {
				double phase = 2. * pi * hz * n / rate;
				double y = filter.process(.01 * std::cos(phase));
				if (n >= 1152 * 3)
					measured += std::polar(1., -phase) * y;
			}
			measured *= 2. / (.01 * 1152.);
			Complex s(0., std::tan(pi * hz / rate) / std::tan(pi * 1000. / rate));
			double feedback = 2. * std::pow(10., -.45 / .66);
			Complex den = s*s + s*(feedback - .1) + 1.;
			Complex lo = 1. / den, band = s / den, high = s * (s + feedback) / den;
			Complex expected = (120. / 62.) * (std::max(0., 1. - mode*2.) * lo
				+ (1. - std::abs(mode*2. - 1.)) * band + std::max(0., mode*2. - 1.) * high);
			assert(std::abs(measured - expected) < 1e-5);
		}
	}
}

int main() {
	responseTests();
	driveTests();
	routingTests();
	for (int rate : {44100, 48000, 88200, 96000, 192000})
		oscillator(rate, 440.);
}
