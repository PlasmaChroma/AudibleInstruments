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

void averageTests() {
	// Compare the antiderivative with independent midpoint quadrature.
	// Include sign changes, both fold knees and the constant table tail.
	for (double fold : {0., .1, 1.}) {
		Drive d;
		d.set(1., fold, 5./2.2);
		double x = 0., previous = 0.;
		for (double y : {.05, -.32, .32, 5., 5., 5.00000001, 20., -18., 0.}) {
			double sum = 0.;
			const int steps = 65536;
			for (int i = 0; i < steps; ++i)
				sum += d.process(x + (y-x)*(i+.5)/steps);
			assert(std::abs(d.average(y, previous) - sum/steps) < 1e-5);
			x = y;
		}
	}
}

void oscillator(double rate) {
	const double target = 440.;
	// Full-resonance SPICE BP at the two nominal pitches.
	const double reference[] = {438.424405, 874.362883};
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
		assert(std::abs(1200. * std::log2(hz / reference[i])) < 5.);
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
	assert(std::abs(parallel.main - (.485655 * parallel.out[0] + .514295 * parallel.out[1])) < .0002);
	assert(parallel.out[1] > .85 && parallel.out[1] < single.out[0]);
	assert(series.main > 1.6 && std::abs(series.main - series.out[1]) < 1e-6);
	assert(patched.main == 0 && patched.out[0] == single.out[0]);
	assert(std::abs(dc(0, false, .5).main / single.main - .06793) < .0005);
	assert(std::abs(dc(0, false, 1).main) < .001);
}

// Complex response of the linearized filter in spec/04-filter-core.md.
// Use coherent bins and the bilinear frequency mapping at the internal rate.
void responseTests() {
	using Complex = std::complex<double>;
	const double rate = 144000., pi = std::acos(-1.);
	// Analytic loaded servo coefficients for each knob setting.
	for (double mode : {0., .25, .5, .75, 1.}) {
		for (double hz : {250., 1000., 4000.}) {
			Filter filter;
			filter.set(1000., .45, mode, rate);
			Complex measured{};
			for (int n = 0; n < 1152 * 4; ++n) {
				double phase = 2. * pi * hz * n / rate;
				double y = filter.process(1e-6 * std::cos(phase));
				if (n >= 1152 * 3)
					measured += std::polar(1., -phase) * y;
			}
			measured *= 2. / (1e-6 * 1152.);
			double cap = 2*pi*1000.*30e3*100e-12;
			double scale = std::sqrt(1. + .68*cap);
			Complex s(0., std::tan(pi*hz/rate) / (scale*std::tan(pi*1000./(scale*rate))));
			double feedback = 2. * std::pow(10., -.45 / .66);
			Complex den = (1.+cap)*s*s + s*(feedback - .1) + 1.;
			Complex lo = 1. / den, band = s / den, high = 1. - lo + .1*band;
			double w = 100.*mode / (50. + 10.*mode*(1.-mode));
			double c = limit(w-.02, 0., 1.), a = limit(w-1., 0., 1.);
			Complex diff = 1. - std::polar(1., -2.*pi*hz/rate);
			lo *= 1. - diff*diff/12.;
			Complex expected = (120. / 62.) * ((1.-c)*lo + c*(1.-a)*band + c*a*high);
			expected /= Complex(1., 2.*rate*120e3*68e-12*std::tan(pi*hz/rate));
			assert(std::abs(measured - expected) < 1e-5);
		}
	}
}

int main() {
	responseTests();
	driveTests();
	averageTests();
	routingTests();
	for (int rate : {44100, 48000, 88200, 96000, 192000})
		oscillator(rate);
}
