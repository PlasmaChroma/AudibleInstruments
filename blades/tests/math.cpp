// Check accelerated operations against direct math and unassisted searches.
#include "../../src/Blades/engine.hpp"
#include <cassert>
#include <iostream>

using namespace blades;

double reference(double x, double k, double cap) {
	if (x < 1.) {
		double d = 1. + cap - .14*x;
		return 2.*x/(d + std::sqrt(d*d + .56*x));
	}
	auto voltage = [=](int i) {
		double b = curve[i].clip;
		return b + cap*charge(b) + k*(curve[i].input-b);
	};
	int lo = 0, hi = last;
	while (hi-lo > 1) {
		int i = (hi+lo)/2;
		if (voltage(i) < x)
			lo = i;
		else
			hi = i;
	}
	double t = std::min(1., (x-voltage(lo))/(voltage(hi)-voltage(lo)));
	return curve[lo].clip + t*(curve[hi].clip-curve[lo].clip);
}

void interpolationTests() {
	// All banks must evaluate the original degree-five interpolation.
	Control c;
	c.pending = 1;
	auto check = [&](double t, const Weights& w) {
		for (int tap = 0; tap < 6; ++tap) {
			double expected = 1.;
			for (int i = 0; i < 6; ++i) {
				c.x[i] = i == tap;
				if (i != tap)
					expected *= (t + 2. - i)/(tap - i);
			}
			assert(std::abs(c.at(w) - expected) < 1e-13);
		}
	};
	for (int n = 1; n <= maxSteps; ++n)
		for (int j = 0; j < n; ++j)
			check(double(j)/n, phases.integer[n*(n-1)/2 + j]);
	for (int j = 0; j < 80; ++j)
		check(.5 + j/80., phases.fixed88[j]);
	for (int j = 0; j < 3; ++j)
		check(.5 + j/3., phases.fixed96[j]);
}

int main() {
	interpolationTests();
	double expError = 0., gainError = 0., warpError = 0., limitError = 0.;
	for (int i = 0; i <= 400000; ++i) {
		double t = i/400000.;
		double x = 80.*t-56.;
		expError = std::max(expError, std::abs(fastExp2(x)/std::exp2(x)-1.));
		double r = 5.*t-1.;
		gainError = std::max(gainError, std::abs(driveGain(r) - std::min(std::pow(10., .9/.66), std::pow(std::max(0., r), 3.02))));
		double a = .7*t, scale2 = 1. + .3*t;
		if (i)
			warpError = std::max(warpError, std::abs(prewarp(a, scale2)/(std::sqrt(scale2)*std::tan(a/std::sqrt(scale2)))-1.));
	}
	for (double rate : {44100., 48000., 88200., 96000., 120000., 132300., 144000., 176400., 192000., 384000., 768000.}) {
		auto grid = outputIndex.find(rate);
		double k = 2./(1.+2.*rate*120e3*68e-12);
		for (int i = 0; i <= 131072; ++i) {
			double x = i/8192.;
			limitError = std::max(limitError, std::abs(outputLimiter(-x, k, grid)+reference(x, k, 0.)));
		}
	}
	for (double k : {0., 1e-8, .003, .01, .1, .2, .45, 1., 2., 2.1}) {
		for (double cap : {0., .01, .024999, .025, .15, .46}) {
			for (int i = 0; i <= 65536; ++i) {
				double x = i/4096.;
				limitError = std::max(limitError, std::abs(limiter(x, k, cap)-reference(x, k, cap)));
			}
		}
	}
	for (int i = 0; i <= 1024; ++i)
		assert(curve[i].input == i / 128.);
	for (int i = 1024; i < last; ++i)
		assert(curve[i+1].input-curve[i].input > 1./16.);
	Drive drive;
	double old = 0.;
	for (int i = 0; i <= 32768; ++i) {
		double fold = (i%71)/70.;
		drive.setRatio(1., fold);
		double x = i/128.-128.;
		int j = std::lower_bound(curve+1, curve+last, std::abs(x),
			[](CurvePoint p, double v) { return p.input < v; }) - curve;
		double a = curve[j-1].input, b = curve[j].input;
		double t = (std::abs(x)-a)/(b-a);
		auto y = [&](int n) { return drive.clipWeight*curve[n].clip + drive.foldWeight*curve[n].fold; };
		double expected = (1.-t)*y(j-1) + t*y(j);
		assert(std::abs(drive.process(x) - (x < 0. ? -expected : expected)) < 1e-12);
		// The two halves sum to the exact unweighted interval integral,
		// including when R80 changes between successive calls.
		double carry = drive.carry;
		double left = drive.average(x) - carry;
		double mean = (drive.endpoint(x).first - drive.endpoint(old).first)/(x-old);
		assert(std::abs(left + drive.carry - mean) < 1e-9);
		old = x;
	}
	std::cout << "Maximum errors (exp2 relative, gain absolute, warp relative, limiter volts) "
		<< expError << " " << gainError << " " << warpError << " " << limitError << std::endl;
	assert(expError < 2e-12 && gainError < 1e-9 && warpError < 1e-8 && limitError < 1e-12);
}
