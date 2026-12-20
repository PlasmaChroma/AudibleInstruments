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

// Test the complete CV path on both channels at low audio levels.
// The two DC outputs share the same filter and mixer gains.
void driveCVTests() {
	for (auto quality : {Quality::High, Quality::Balanced, Quality::Economy}) {
		Engine e;
		e.init(48000., quality);
		Frame f;
		f.patched = true;
		for (auto& ch : f.ch) {
			ch.audio = .001;
			ch.pitch = 10.;
			ch.drive = 1.;
			ch.fold = 0.;
			ch.resonance = .45;
		}
		for (double cv : {5./2.2, 2.7, 3., 5., 7., 10., 3., 5./2.2}) {
			f.ch[1].driveCV = cv;
			Output out;
			for (int i = 0; i < 4800; ++i)
				out = e.process(f);
			double ratio = std::min(std::pow(10., .9/.66),
				std::pow(100./62. + cv/5. - .01, 3.02))
				/ std::pow(100./62. + 1./2.2 - .01, 3.02);
			assert(std::abs(out.out[0]) > .001);
			assert(std::abs(out.out[1]/out.out[0] - ratio) < .001);
		}
	}
}

void averageTests() {
	// Compare the antiderivative with independent midpoint quadrature.
	// Include sign changes, both fold knees and the constant table tail.
	for (double fold : {0., .1, 1.}) {
		Drive d;
		d.set(1., fold, 5./2.2);
		double x = 0., carry = 0.;
		for (double y : {.05, -.32, .32, 5., 5., 5.00000001, 20., -18., 0.}) {
			double left = 0., right = 0.;
			const int steps = 65536;
			for (int i = 0; i < steps; ++i) {
				double t = (i+.5)/steps;
				double sample = d.process(x + (y-x)*t);
				left += (1.-t)*sample;
				right += t*sample;
			}
			assert(std::abs(d.average(y) - (carry + left/steps)) < 1e-5);
			carry = right/steps;
			x = y;
		}
	}
}

void onsetTests() {
	// Check both sides of each independently simulated phase boundary.
	std::ifstream file("blades/reference/onset.csv");
	std::string row;
	std::getline(file, row);
	int count = 0;
	double error = 0.;
	while (std::getline(file, row)) {
		double hz = std::stod(row), ref = std::stod(row.substr(row.find(',') + 1));
		for (double rate : {132300., 144000., 176400., 192000.}) {
			double lo = .8, hi = .9;
			for (int i = 0; i < 24; ++i) {
				Filter f;
				f.set(hz, (lo+hi)/2., .5, rate);
				(f.oscillating ? hi : lo) = (lo+hi)/2.;
			}
			error = std::max(error, std::abs(hi-ref));
			for (double offset : {-.003, .003}) {
				Filter f;
				f.set(hz, ref+offset, .5, rate);
				double first = 0., last = 0.;
				for (int n = 0; n < 60.*rate/hz; ++n) {
					double cycles = n*hz/rate;
					f.process(cycles < .05 ? .002 : 0.);
					if (cycles > 5. && cycles < 15.)
						first = std::max(first, std::abs(f.meanBP));
					if (cycles > 50.)
						last = std::max(last, std::abs(f.meanBP));
				}
				assert(offset*(last-first) > 0.);
			}
			++count;
		}
	}
	std::cout << "Maximum onset error " << error*1000 << " mV" << std::endl;
	assert(count == 24 && error < .001);
}

void controlTests() {
	assert(std::abs(12.*fmAmount(.5)-5.8892) < .001);
	assert(fmAmount(0.) == 0. && fmAmount(1.) == 1. && fmAmount(-1.) == -1.);
	Engine engine;
	Frame frame;
	engine.init(48000.);
	frame.shift = true;
	frame.ch[0].pitch = std::log2(440.);
	frame.ch[1].pitch = .5*std::log2(8.*18000.);
	for (int n = 0; n < 128; ++n)
		engine.process(frame);
	assert(std::abs(engine.oldPitch[0]-engine.oldPitch[1]) < 1e-10);
	frame.ch[0].pitch += 1.;
	for (int n = 0; n < 128; ++n)
		engine.process(frame);
	assert(std::abs(engine.oldPitch[1]-std::log2(880.)) < 1e-10);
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
void responseTests(double cutoff, int steps) {
	using Complex = std::complex<double>;
	const double rate = 144000., pi = std::acos(-1.);
	// Analytic loaded servo coefficients for each knob setting.
	for (double mode : {0., .25, .5, .75, 1.}) {
		for (double hz : {250., 1000., 4000.}) {
			Filter filter;
			filter.set(cutoff, .45, mode, rate);
			assert(filter.single == (steps == 1));
			Complex measured{};
			for (int n = 0; n < 1152 * 4; ++n) {
				double phase = 2. * pi * hz * n / rate;
				double y = filter.process(1e-6 * std::cos(phase));
				if (n >= 1152 * 3)
					measured += std::polar(1., -phase) * y;
			}
			measured *= 2. / (1e-6 * 1152.);
			double cap = 2*pi*cutoff*30e3*100e-12;
			double scale = std::sqrt(1. + .68*cap);
			double feedback = 2. * std::pow(10., -.45 / .66);
			double lag = cutoff/16e6 * (4.1 + .69/(1.+cap));
			double w = 100.*mode / (50. + 10.*mode*(1.-mode));
			double c = limit(w-.02, 0., 1.), a = limit(w-1., 0., 1.);
			auto response = [&](double angle) {
				Complex s(0., std::tan(angle/2.) / (scale*std::tan(pi*cutoff/(steps*scale*rate))));
				Complex den = (1.+cap)*s*s + s*(feedback - .1 - lag) + 1.;
				Complex lo = 1. / den, band = s / den, high = 1. - lo + .1*band;
				Complex diff = 1. - std::polar(1., -angle);
				lo *= 1. - diff*diff/12.;
				return (120. / 62.) * ((1.-c)*lo + c*(1.-a)*band + c*a*high);
			};
			// Holding the input and averaging the two half steps includes
			// a weighted image from the upper half of the solver band.
			double angle = 2.*pi*hz/(rate*steps);
			double weight = steps == 1 ? 1. : .5*(1.+std::cos(angle));
			Complex expected = weight*response(angle) + (1.-weight)*response(angle+pi);
			expected /= Complex(1., 2.*rate*120e3*68e-12*std::tan(pi*hz/rate));
			assert(std::abs(measured - expected) < 1e-5);
		}
	}
}

// Corrected-Zener SPICE, fold patch in rack_audit.py with routing at noon.
// Measure channel 2 after cancellation of the raw and filtered signals.
void cancellationTests() {
	for (int rate : {48000, 96000}) {
		for (auto test : {std::pair<double, double>{.001, .0015013463},
				{.1, .29875669}, {1., .56312586}, {5., 1.73049616}}) {
			Engine e;
			e.init(rate);
			Frame f;
			f.routing = .5;
			for (int i = 0; i < 2; ++i) {
				auto& c = f.ch[i];
				c.pitch = 3. + (i ? .69 : .83)*std::log2(18000./8.);
				c.resonance = resonancePort(i ? .3 : .4, 0.);
				c.drive = i ? .52 : .69;
				c.fold = i ? .84 : .93;
				c.mode = i ? .64 : .1;
			}
			double re = 0., im = 0.;
			for (int n = 0; n < rate/10; ++n) {
				double phase = 2.*std::acos(-1.)*8200.*n/rate;
				f.ch[0].audio = test.first*std::sin(phase);
				double y = e.process(f).out[1];
				if (n >= rate/10 - rate/100) {
					re += y*std::cos(phase);
					im += y*std::sin(phase);
				}
			}
			double rms = std::sqrt(2.*(re*re + im*im))/(rate/100);
			assert(std::abs(20.*std::log10(rms/test.second)) < 1.);
		}
	}
}

void qualityTests() {
	Engine e;
	Frame f;
	f.patched = true;
	f.routing = .5;
	for (auto& c : f.ch) {
		c.pitch = 10.;
		c.audio = .5;
	}
	for (int host : {44100, 48000, 88200, 96000, 176400, 192000}) {
		for (auto quality : {Quality::High, Quality::Balanced, Quality::Economy}) {
			e.init(host, quality);
			double expected = host;
			if (host <= 96000 && quality == Quality::High)
				expected = host * (host <= 48000 ? 3 : 2);
			if (host <= 96000 && quality == Quality::Balanced)
				expected = host <= 48000 ? 2*host : 144000;
			assert(e.rate == expected);
			for (int n = 0; n < 4096; ++n) {
				Output out = e.process(f);
				if (e.conversion == Conversion::Fixed) {
					int p = e.fixed.phase;
					assert(p >= 0 && p < e.bank->step);
					assert(((n+1)*e.bank->ticks+p) % e.bank->step == 0);
				}
				if (n >= 3584) {
					assert(out.main > .9 && out.main < 1.);
					assert(std::abs(out.out[0] - out.out[1]) < 1e-9);
					assert(std::abs(out.main - out.out[0]) < 1e-9);
				}
			}
		}
	}
	// Keep the original conversion for untested host rates.
	for (int rate : {32000, 64000, 384000})
		assert(conversionFor(rate, Quality::Economy) == Conversion::Normal);
}

int main() {
	cancellationTests();
	qualityTests();
	onsetTests();
	controlTests();
	responseTests(1000., 1);
	responseTests(4000., 2);
	driveTests();
	driveCVTests();
	averageTests();
	routingTests();
	for (int rate : {44100, 48000, 88200, 96000, 192000})
		oscillator(rate);
}
