// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "../Shelves/aafilter.hpp"
#include <cmath>

namespace blades {

enum class Quality { High, Balanced, Economy };
enum class Conversion { Normal, Double, Fixed, Native };

inline Conversion conversionFor(double host, Quality quality) {
	bool low = host == 44100. || host == 48000.;
	bool mid = host == 88200. || host == 96000.;
	if (quality == Quality::Balanced && (low || mid))
		return low ? Conversion::Double : Conversion::Fixed;
	if (quality == Quality::Economy && (low || mid))
		return Conversion::Native;
	// Retain the existing 1x filters at high rates and the tested
	// oversampling factors for lower and nonstandard Rack rates.
	return Conversion::Normal;
}

// Elliptic sections derived from Shelves' downsampling prototypes by
// bilinear frequency transformation to keep the 20 kHz passband at 2x.
// Input stopband starts at (2*host - 20 kHz)/3, output at host - 20 kHz.
template<class Base>
struct RateFilter : Base {
	void init(double host, bool input, Conversion conversion) {
		if (conversion == Conversion::Normal) {
			this->Init(host);
			return;
		}
		if (conversion != Conversion::Double)
			return;
		static const shelves::SOSCoefficients in44[] = {
			{{5.992985513e-04f, 1.125115224e-03f, 5.992985513e-04f}, {-1.137434269e+00f, 3.662605677e-01f}},
			{{1.667540173e+00f, 2.013046364e+00f, 1.667540173e+00f}, {-9.115650003e-01f, 5.125431655e-01f}},
			{{1.323906410e+00f, 7.982017193e-01f, 1.323906410e+00f}, {-6.393741910e-01f, 6.906021860e-01f}},
			{{1.163974810e+00f, 2.939443258e-01f, 1.163974810e+00f}, {-4.379841591e-01f, 8.269379918e-01f}},
			{{1.091826327e+00f, 8.466762564e-02f, 1.091826327e+00f}, {-3.220615808e-01f, 9.155135864e-01f}},
			{{1.065244925e+00f, 6.694550855e-03f, 1.065244925e+00f}, {-2.734748614e-01f, 9.747489824e-01f}},
		};
		static const shelves::SOSCoefficients out44[] = {
			{{6.664437438e-04f, 1.262003786e-03f, 6.664437438e-04f}, {-1.089091673e+00f, 3.427230083e-01f}},
			{{1.847444263e+00f, 2.398471270e+00f, 1.847444263e+00f}, {-8.403403343e-01f, 5.005343980e-01f}},
			{{1.414029520e+00f, 1.051721579e+00f, 1.414029520e+00f}, {-5.498935348e-01f, 6.915398991e-01f}},
			{{1.225439783e+00f, 5.204736576e-01f, 1.225439783e+00f}, {-3.487950827e-01f, 8.414594750e-01f}},
			{{1.158432917e+00f, 3.351709921e-01f, 1.158432917e+00f}, {-2.570286694e-01f, 9.511662407e-01f}},
		};
		static const shelves::SOSCoefficients both48[] = {
			{{5.576745573e-04f, 1.040733188e-03f, 5.576745573e-04f}, {-1.174557743e+00f, 3.852987628e-01f}},
			{{1.628521613e+00f, 1.874007837e+00f, 1.628521613e+00f}, {-9.706726946e-01f, 5.266039979e-01f}},
			{{1.311083557e+00f, 6.969495948e-01f, 1.311083557e+00f}, {-7.263132826e-01f, 7.029812687e-01f}},
			{{1.171395139e+00f, 2.273783469e-01f, 1.171395139e+00f}, {-5.545176533e-01f, 8.456462746e-01f}},
			{{1.121917721e+00f, 6.147721715e-02f, 1.121917721e+00f}, {-4.795726600e-01f, 9.522206837e-01f}},
		};
		if (host == 48000.)
			this->filter_.Init(5, both48);
		else if (input)
			this->filter_.Init(6, in44);
		else
			this->filter_.Init(5, out44);
	}
};

// The short Blackman-Harris sinc design follows 403-Repro's
// ResamplerCoefficientCache. Only the exact rational phases are needed.
// Build both immutable banks at plugin load, outside the audio callback.
struct FixedBank {
	int ticks, step;
	double input[80][16];
	double output[49][24];

	template<int N>
	static void design(double (&row)[N], double phase, double cutoff, bool reverse) {
		const double pi = 3.14159265358979323846;
		double sum = 0.;
		for (int i = 0; i < N; ++i) {
			double pos = i + phase;
			double u = 2.*pi*pos/(N-1);
			double w = pos > N-1 ? 0. : .35875 - .48829*std::cos(u)
				+ .14128*std::cos(2.*u) - .01168*std::cos(3.*u);
			double x = pi*(pos - .5*(N-1));
			double value = w*(x == 0. ? 2.*cutoff : std::sin(2.*cutoff*x)/x);
			row[reverse ? N-1-i : i] = value;
			sum += value;
		}
		for (double& c : row)
			c /= sum;
	}

	FixedBank(int ticks, int step) : ticks(ticks), step(step) {
		for (int p = 0; p < ticks; ++p)
			design(input[p], double(p)/ticks, .45, false);
		for (int p = 0; p < step; ++p)
			design(output[p], double(p)/step, .5*step/ticks, true);
	}
};

static const FixedBank fixed88(80, 49), fixed96(3, 2);

template<int N>
struct History {
	double samples[2*N] = {};
	int head = 0;

	void push(double x) {
		head = head ? head-1 : N-1;
		samples[head] = samples[head+N] = x;
	}

	double read(const double (&weights)[N]) const {
		const double* x = samples + head;
		double a = 0., b = 0., c = 0., d = 0.;
		for (int i = 0; i < N; i += 4) {
			a += x[i]*weights[i];
			b += x[i+1]*weights[i+1];
			c += x[i+2]*weights[i+2];
			d += x[i+3]*weights[i+3];
		}
		return (a+b)+(c+d);
	}
};

} // namespace blades
