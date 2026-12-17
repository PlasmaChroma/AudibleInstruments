// SPDX-License-Identifier: GPL-3.0-or-later
// Circuit derivations and model limitations are in blades/spec/.
#pragma once
#include <algorithm>
#include <cmath>
#include "../Shelves/aafilter.hpp"

namespace blades {

inline double limit(double x, double lo, double hi) {
	return std::max(lo, std::min(x, hi));
}

struct CurvePoint {
	double input, clip, fold;
};

static constexpr CurvePoint curve[] = {
#include "drive_table.inc"
};
static constexpr int last = sizeof(curve) / sizeof(curve[0]) - 1;

// The input column represents current in units of 1 V / 30 kOhm.
// Resolve the knee densely, with a coarser grid past the last fold.
inline int interval(double x) {
	if (x < 8.)
		return int(x * 128.);
	int lo = 1024, hi = last;
	while (hi - lo > 1) {
		int mid = (hi + lo) / 2;
		if (curve[mid].input < x)
			lo = mid;
		else
			hi = mid;
	}
	return lo;
}

struct Drive {
	double clipWeight, foldWeight, gain;

	void set(double drive, double fold, double cv) {
		// Loaded R17 wiper and IC4A servo. R27, R41 and the 5k control
		// input make the signal cell see 3.02 times the servo voltage.
		double ratio = 100. * drive / (62. + 10. * drive * (1. - drive)) + cv / 5. - .01;
		gain = std::min(10., std::pow(std::max(0., ratio), 3.02));
		// R80's wiper is grounded. fold is electrical travel.
		double upper = 10. * (1. - fold);
		double lower = 10. * fold;
		clipWeight = 200. * upper / (30. * 62. + (30. + 62.) * upper);
		foldWeight = 200. * lower / (5.1 * 5.1 + 10.2 * lower);
	}

	double process(double input) const {
		double x = std::min(128., std::abs(input) * gain);
		int i = interval(x);
		const auto& a = curve[i];
		const auto& b = curve[i + 1];
		double t = (x - a.input) / (b.input - a.input);
		double y = clipWeight * (a.clip + t * (b.clip - a.clip))
			+ foldWeight * (a.fold + t * (b.fold - a.fold));
		return input < 0. ? -y : y;
	}
};

// At each sampled junction voltage v, input - clip is the diode current
// times 30k. Invert u = v + k * 30k * I(v) on that monotone grid. This
// solves the instantaneous feedback without a one-sample delay.
inline double limiter(double u, double k) {
	double x = std::abs(u);
	if (x < 1.)
		return u;
	auto residual = [k](int i) {
		return curve[i].clip + k * (curve[i].input - curve[i].clip);
	};
	int lo = 0, hi = last;
	while (hi - lo > 1) {
		int mid = (lo + hi) / 2;
		if (residual(mid) < x)
			lo = mid;
		else
			hi = mid;
	}
	double t = std::min(1., (x - residual(lo)) / (residual(hi) - residual(lo)));
	return std::copysign(curve[lo].clip + t * (curve[hi].clip - curve[lo].clip), u);
}

struct Filter {
	double zBP = 0., zLP = 0.;
	double g = 0., inv = 1., mode = 0.;
	bool oscillating = false;

	void set(double hz, double resonance, double morph, double rate) {
		g = std::tan(3.141592653589793 * limit(hz, .1, std::min(24114., rate * .42)) / rate);
		// R142 returns twice the VCA gain. R122 adds positive feedback.
		double damping = 2. * std::exp(-3.488765 * std::max(0., resonance)) - .1;
		inv = 1. / (1. + g * (g + damping));
		mode = limit(morph, 0., 1.);
		// Seed a silent oscillator once when it crosses into negative damping.
		if (damping < 0. && !oscillating)
			zBP += 1e-5;
		oscillating = damping < 0.;
	}

	double process(double x) {
		// Trapezoidal BP and LP integrators, with D21/D24 at the BP cell input.
		double bp = limiter((zBP + g * (x + zLP)) * inv, g * inv);
		double lp = limit(zLP - g * bp, -11., 11.);
		zBP = 2. * bp - zBP;
		zLP = 2. * lp - zLP;
		double hp = limit(-x - lp - .1 * bp, -11., 11.);
		// IC12A/B crossfade signed taps. The output limiter uses two
		// series pairs and 120k feedback instead of the drive's 30k.
		double y = mode < .5 ? -lp + 2. * mode * (bp + lp)
			: bp - (2. * mode - 1.) * (hp + bp);
		return 2. * limiter(y * (60. / 62.), 2.);
	}
};

struct Channel {
	double audio = 0.;
	double pitch = 0.; // log2(Hz), including frequency CV
	double drive = .43;
	double driveCV = 5. / 2.2;
	double fold = 0.; // physical pot travel
	double resonance = 0.;
	double mode = 0.;
};

struct Frame {
	Channel ch[2];
	double routing = 0.;
	bool patched = false;
	bool shift = false;
};

struct Output {
	double out[2] = {};
	double main = 0.;
	double level[2] = {};
};

struct Engine {
	int factor = 1;
	double rate = 0., driveAlpha = 0.;
	double driven[2] = {};
	Filter filters[2];
	shelves::UpsamplingAAFilter<double> up[2];
	shelves::DownsamplingAAFilter<double> down[3];

	void init(double sampleRate) {
		factor = shelves::OversamplingFactor(sampleRate);
		rate = sampleRate * factor;
		driveAlpha = 1. - std::exp(-1. / (rate * 200e3 * 18e-12));
		for (int i = 0; i < 2; ++i) {
			filters[i] = Filter{};
			driven[i] = 0.;
			up[i].Init(sampleRate);
		}
		for (auto& f : down)
			f.Init(sampleRate);
	}

	double channel(int i, const Drive& drive, double x) {
		driven[i] += driveAlpha * (drive.process(x) - driven[i]);
		return filters[i].process(driven[i]);
	}

	Output process(const Frame& frame) {
		Output output;
		Drive drives[2];
		for (int i = 0; i < 2; ++i) {
			const auto& c = frame.ch[i];
			// Approximate the 10k audio taper with 10% resistance at noon.
			double fold = (std::pow(81., c.fold) - 1.) / 80.;
			drives[i].set(c.drive, fold, c.driveCV);
			double pitch = c.pitch;
			if (i == 1 && frame.shift)
				pitch += frame.ch[0].pitch - .5 * std::log2(8. * 18000.);
			filters[i].set(std::exp2(limit(pitch, -4., 15.)), c.resonance, c.mode, rate);
		}
		// Sheet 5. The second input only moves toward series past noon.
		double mix = limit(frame.routing, 0., 1.);
		double series = std::max(0., 2. * mix - 1.);
		for (int j = 0; j < factor; ++j) {
			double x = up[0].Process(j == 0 ? frame.ch[0].audio * factor : 0.);
			double y = up[1].Process(j == 0 ? frame.ch[1].audio * factor : 0.);
			double a = channel(0, drives[0], x);
			if (!frame.patched)
				y = (x + series * (a - x)) * (30. / 31.); // R194 into R34
			double b = channel(1, drives[1], y);
			output.out[0] = down[0].Process(a);
			output.out[1] = down[1].Process(b);
			output.main = down[2].Process(a + mix * (b - a));
			for (int i = 0; i < 2; ++i)
				output.level[i] = std::max(output.level[i], std::abs(driven[i]));
		}
		return output;
	}
};

} // namespace blades
