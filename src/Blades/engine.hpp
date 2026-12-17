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

// Approximate charge of the opposed junctions, normalized to 100 pF
// at zero bias. The effective capacitance falls as the swing increases.
inline double charge(double b) {
	return b / (1. + .14 * std::abs(b));
}

// Exact antiderivatives of the piecewise linear drive curves.
// Initialized once when the plugin loads, shared by every voice.
struct CurveData {
	double clip[last+1] = {}, fold[last+1] = {};
	double junction[last+1] = {};
	CurveData() {
		for (int i = 1; i <= last; ++i) {
			const auto& a = curve[i-1];
			const auto& b = curve[i];
			junction[i] = charge(b.clip);
			double half = .5 * (b.input - a.input);
			clip[i] = clip[i-1] + half * (a.clip + b.clip);
			fold[i] = fold[i-1] + half * (a.fold + b.fold);
		}
	}
};

static const CurveData areas;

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

	double shape(double x, bool integral) const {
		double mag = std::min(128., std::abs(x));
		int i = interval(mag);
		const auto& a = curve[i];
		const auto& b = curve[i + 1];
		double dx = mag - a.input;
		double t = dx / (b.input - a.input);
		double start = clipWeight * a.clip + foldWeight * a.fold;
		double end = clipWeight * b.clip + foldWeight * b.fold;
		double y = start + t * (end - start);
		if (integral)
			return clipWeight * areas.clip[i] + foldWeight * areas.fold[i]
				+ .5 * dx * (start + y) + (std::abs(x) - mag) * y;
		return x < 0. ? -y : y;
	}

	double process(double input) const {
		return shape(input * gain, false);
	}

	double average(double input, double& previous) const {
		double x = input * gain, old = previous;
		previous = x;
		if (std::abs(x - old) < 1e-5)
			return shape(.5 * (x + old), false);
		return (shape(x, true) - shape(old, true)) / (x - old);
	}
};

// Loaded R14 (100k summing resistor) and R127 (two 100k loads).
inline double resonancePort(double knob, double cv) {
	return std::max(0., knob / (1. + .1 * knob * (1. - knob)) + .2 * cv);
}

struct Morph {
	double low, band, high;
	Morph(double knob = 0., double cv = 0.) {
		double w = 2. * (knob / (1. + .2 * knob * (1. - knob)) + .2 * cv);
		double a = limit(w - 1., 0., 1.);
		double c = limit(w - .02, 0., 1.);
		low = 1. - c;
		band = c * (1. - a);
		high = c * a;
	}
};

struct Routing {
	double mix, series;
	Routing(double knob, double cv = 0.) {
		// R128 into R29 with offset from R28. Servo references differ by 2x.
		double q = (1. - knob) * 100. / (95.3 + 10. * knob * (1. - knob))
			- 100. / 3900. - .2 * cv;
		mix = 1. - limit(q, 0., 1.);
		series = 1. - limit(2. * q, 0., 1.);
	}
};

// At each sampled junction voltage v, input - clip is the diode current
// times 30k. Invert u = v + k * 30k * I(v) on that monotone grid. This
// solves the instantaneous feedback without a one-sample delay.
inline double limiter(double u, double k, double cap = 0.) {
	double x = std::abs(u);
	if (x < 1.) {
		if (cap == 0.)
			return u;
		// Invert x = b + cap * charge(b) below conduction.
		double d = 1. + cap - .14 * x;
		return 2. * u / (d + std::sqrt(d*d + .56*x));
	}
	auto residual = [k, cap](int i) {
		return curve[i].clip + cap * areas.junction[i] + k * (curve[i].input - curve[i].clip);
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
	double g = 0., inv = 1., cap = 0., bp = 0.;
	double outputState = 0., outputGain = 0., lastLP = 0., lastDelta = 0.;
	Morph mode;
	bool oscillating = false;

	void set(double hz, double resonance, double morph, double rate, double cv = 0.) {
		double omega = 2. * 3.141592653589793 * limit(hz, .1, std::min(24114., rate * .42));
		// D21/D24 shunt the BP input. Preserve voltage across tuning changes.
		double next = omega * 30e3 * 100e-12;
		zBP += (next - cap) * charge(bp);
		cap = next;
		double scale = std::sqrt(1. + .68 * cap);
		g = scale * std::tan(.5 * omega / (scale * rate));
		// R142 returns twice the VCA gain. R122 adds positive feedback.
		double damping = 2. * std::exp(-3.488765 * std::max(0., resonance)) - .1;
		inv = 1. / (1. + g * (g + damping));
		mode = Morph(morph, cv);
		// R153 sees C86 in parallel with four 200 pF junctions in series.
		outputGain = 1. / (1. + 2. * rate * 120e3 * (18e-12 + 50e-12));
		// Seed a silent oscillator once when it crosses into negative damping.
		if (damping < 0. && !oscillating)
			zBP += 1e-5;
		oscillating = damping < 0.;
	}

	double process(double x) {
		// Trapezoidal BP and LP integrators, with D21/D24 at the BP cell input.
		bp = limiter((zBP + g * (x + zLP)) * inv, g * inv, cap * inv);
		double lp = limit(zLP - g * bp, -11., 11.);
		zBP = 2. * (bp + cap * charge(bp)) - zBP;
		zLP = 2. * lp - zLP;
		double hp = limit(-x - lp - .1 * bp, -11., 11.);
		// IC12A/B crossfade signed taps. The output limiter uses two
		// series pairs and 120k feedback instead of the drive's 30k.
		// Compensate the extra integrator between BP and LP. Its
		// trapezoidal response falls by (omega*T)^2/12 above cutoff.
		double delta = lp - lastLP;
		double low = lp - (delta - lastDelta) / 12.;
		lastLP = lp;
		lastDelta = delta;
		double y = -mode.low * low + mode.band * bp - mode.high * hp;
		double out = limiter(outputState + outputGain * (y * (60. / 62.) - outputState),
			2. * outputGain);
		outputState = 2. * out - outputState;
		return 2. * out;
	}
};

struct Channel {
	double audio = 0.;
	double pitch = 0.; // log2(Hz), including frequency CV
	double drive = .43;
	double driveCV = 5. / 2.2;
	double fold = 0.; // physical pot travel
	double resonance = 0.;
	double mode = 0., modeCV = 0.;
};

struct Frame {
	Channel ch[2];
	double routing = 0., routingCV = 0.;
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
	Drive drives[2];
	Channel cached[2];
	bool configured = false;
	double driven[2] = {}, previous[2] = {};
	Filter filters[2];
	shelves::UpsamplingAAFilter<double> up[2];
	shelves::DownsamplingAAFilter<double> down[3];

	void init(double sampleRate) {
		configured = false;
		factor = shelves::OversamplingFactor(sampleRate);
		rate = sampleRate * factor;
		// Match the low-frequency magnitude curvature of R24 with C12
		// and D4/D5, followed by R5 with C6. The interval average
		// already contributes 1/4 sample squared in the linear region.
		double clipRC = 30e3 * (18e-12 + 100e-12);
		double mixRC = 200e3 * 18e-12;
		double variance = rate * rate * (clipRC*clipRC + mixRC*mixRC);
		driveAlpha = std::min(1., 1. / (.5 + std::sqrt(variance)));
		for (int i = 0; i < 2; ++i) {
			filters[i] = Filter{};
			driven[i] = previous[i] = 0.;
			up[i].Init(sampleRate);
		}
		for (auto& f : down)
			f.Init(sampleRate);
	}

	double channel(int i, const Drive& drive, double x) {
		driven[i] += driveAlpha * (drive.average(x, previous[i]) - driven[i]);
		return filters[i].process(driven[i]);
	}

	Output process(const Frame& frame) {
		Output output;
		for (int i = 0; i < 2; ++i) {
			const auto& c = frame.ch[i];
			auto& old = cached[i];
			if (!configured || c.drive != old.drive || c.fold != old.fold || c.driveCV != old.driveCV) {
				// Approximate the 10k audio taper with 10% resistance at noon.
				double fold = (std::pow(81., c.fold) - 1.) / 80.;
				drives[i].set(c.drive, fold, c.driveCV);
			}
			double pitch = c.pitch;
			if (i == 1 && frame.shift)
				pitch += frame.ch[0].pitch - .5 * std::log2(8. * 18000.);
			if (!configured || pitch != old.pitch || c.resonance != old.resonance
					|| c.mode != old.mode || c.modeCV != old.modeCV)
				filters[i].set(std::exp2(limit(pitch, -4., 15.)), c.resonance, c.mode, rate, c.modeCV);
			old = c;
			old.pitch = pitch;
		}
		configured = true;
		Routing route(frame.routing, frame.routingCV);
		for (int j = 0; j < factor; ++j) {
			double x = up[0].Process(j == 0 ? frame.ch[0].audio * factor : 0.);
			double y = up[1].Process(j == 0 ? frame.ch[1].audio * factor : 0.);
			double a = channel(0, drives[0], x);
			if (!frame.patched)
				y = (x + route.series * (a - x)) * (30. / 31.); // R194 into R34
			double b = channel(1, drives[1], y);
			output.out[0] = down[0].Process(a);
			output.out[1] = down[1].Process(b);
			output.main = down[2].Process(a + route.mix * (b - a));
			for (int i = 0; i < 2; ++i)
				output.level[i] = std::max(output.level[i], std::abs(driven[i]));
		}
		return output;
	}
};

} // namespace blades
