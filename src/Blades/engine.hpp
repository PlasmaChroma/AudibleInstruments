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
		setRatio(request(drive, cv), fold);
	}

	static double request(double drive, double cv) {
		return 100. * drive / (62. + 10. * drive * (1. - drive)) + cv / 5. - .01;
	}

	void setRatio(double ratio, double fold) {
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
		double w = request(knob, cv);
		double a = limit(w - 1., 0., 1.);
		double c = limit(w - .02, 0., 1.);
		set(a, c);
	}
	static double request(double knob, double cv) {
		return 2. * (knob / (1. + .2 * knob * (1. - knob)) + .2 * cv);
	}
	void set(double a, double c) {
		low = 1. - c;
		band = c * (1. - a);
		high = c * a;
	}
};

struct Routing {
	double mix, series;
	Routing(double knob, double cv = 0.) {
		double q = request(knob, cv);
		mix = 1. - limit(q, 0., 1.);
		series = 1. - limit(2. * q, 0., 1.);
	}
	static double request(double knob, double cv) {
		// R128 into R29 with offset from R28. Servo references differ by 2x.
		return (1. - knob) * 100. / (95.3 + 10. * knob * (1. - knob))
			- 100. / 3900. - .2 * cv;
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
	// In the fine grid use the nonconducting solution as a first
	// bracket. Check both ends before falling back to bisection.
	if (x < 3.) {
		double d = 1. + cap - .14*x;
		int i = int(256.*x / (d + std::sqrt(d*d + .56*x)));
		if (residual(i) > x)
			hi = i;
		else if (residual(i+1) < x)
			lo = i+1;
		else {
			lo = i;
			hi = i+1;
		}
	}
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
	double zBP = 0., zLP = 0., meanBP = 0., meanLP = 0.;
	double g = 0., inv = 1., cap = 0., bp = 0.;
	double outputState = 0., outputGain = 0., lastLP = 0., lastDelta = 0.;
	Morph mode;
	bool oscillating = false;

	void set(double hz, double resonance, double morph, double rate, double cv = 0.) {
		hz = limit(hz, .1, std::min(24114., rate * .42));
		double omega = 2. * 3.141592653589793 * hz;
		// D21/D24 shunt the BP input. Preserve voltage across tuning changes.
		double next = omega * 30e3 * 100e-12;
		zBP += (next - cap) * charge(bp);
		cap = next;
		double scale = std::sqrt(1. + .68 * cap);
		g = scale * std::tan(.25 * omega / (scale * rate));
		// R142 returns twice the VCA gain. R122 adds positive feedback.
		double damping = 2. * std::exp(-3.488765 * std::max(0., resonance)) - .1;
		// First-order phase lag of IC14A/B/D at the BP crossing. The
		// summing amp has noise gain 3.1, the integrators approach unity.
		damping -= hz / 16e6 * (4.1 + .69/(1.+cap));
		inv = 1. / (1. + g * (g + damping));
		mode = Morph(morph, cv);
		// R153 sees C86 in parallel with four 200 pF junctions in series.
		outputGain = 1. / (1. + 2. * rate * 120e3 * (18e-12 + 50e-12));
		// Seed a silent oscillator once when it crosses into negative damping.
		if (damping < 0. && !oscillating)
			zBP += 1e-5;
		oscillating = damping < 0.;
	}

	double integrate(double x) {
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
		return y;
	}

	double process(double x) {
		// Two half steps resolve the BP limiter near self-oscillation.
		// Hold the drive voltage and average both taps before decimation.
		double y = integrate(x);
		double firstBP = bp, firstLP = lastLP;
		y = .5*(y + integrate(x));
		meanBP = .5*(firstBP + bp);
		meanLP = .5*(firstLP + lastLP);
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

// Interpolate the host control stream before the internal circuit solve.
// Six equally spaced samples, evaluated between the two central taps.
struct Control {
	double x[6] = {};
	int pending = 0;

	void push(double value, bool first) {
		if (first) {
			for (auto& sample : x)
				sample = value;
			pending = 0;
			return;
		}
		if (x[5] != value)
			pending = 6;
		if (pending) {
			for (int i = 0; i < 5; ++i)
				x[i] = x[i+1];
			x[5] = value;
			--pending;
		}
	}

	double at(double t) const {
		if (!pending)
			return x[5];
		double a = (t+2.)*(t+1.), b = t*(t-1.), c = (t-2.)*(t-3.);
		return b*c*((t+2.)*x[1]/24. - (t+1.)*x[0]/120.)
			+ a*c*(t*x[3] - (t-1.)*x[2])/12.
			+ a*b*((t-2.)*x[5]/120. - (t-3.)*x[4]/24.);
	}
};

struct Pole {
	double state = 0.;
	double process(double x, double coefficient, bool first) {
		if (first || std::abs(x-state) < 1e-12)
			return state = x;
		double out = state + coefficient * (x-state);
		state = 2.*out - state;
		return out;
	}
};

// For control voltage v and gain g = exp(-k*v), C dv/dt = Iref*(g-target).
// The reciprocal gain then obeys a linear ODE over each constant-input step.
struct Servo {
	double inverse = 1.;
	double process(double target, double step, bool first, double ceiling = 1.) {
		if (first || std::abs(target*inverse - 1.) < 1e-10) {
			inverse = 1. / limit(target, 1e-5, ceiling);
			return limit(target, 0., ceiling);
		}
		if (target <= 0. && inverse == 1e5)
			return 0.;
		if (target >= ceiling && inverse == 1./ceiling)
			return ceiling;
		double t = limit(target, -5., 10.);
		double decay = std::exp(-step*t);
		inverse = limit(inverse*decay + (std::abs(t)<1e-8 ? step : (1.-decay)/t), 1./ceiling, 1e5);
		return inverse == 1e5 ? 0. : 1./inverse;
	}
};

inline double fmAmount(double amount) {
	// 10k attenuverter between two virtual grounds, fed through 100k.
	return amount / (1. + .025*(1. - amount*amount));
}

struct ChannelControls {
	Control pitch, res, mode, drive;
	Pole cutoff, resonance;
	Servo a, c, gain;
};

struct Engine {
	int factor = 1;
	double rate = 0., driveAlpha = 0.;
	Drive drives[2];
	ChannelControls controls[2];
	Control routing;
	Pole topology;
	Servo raw, main;
	double pitchAlpha = 0., resAlpha = 0., routeAlpha = 0., servoStep = 0.;
	double oldPitch[2] = {}, oldRes[2] = {}, oldGain[2] = {}, oldFold[2] = {};
	bool configured = false;
	double driven[2] = {}, previous[2] = {};
	Filter filters[2];
	shelves::UpsamplingAAFilter<double> up[2];
	shelves::DownsamplingAAFilter<double> down[3];

	void init(double sampleRate) {
		configured = false;
		routing = Control{};
		factor = shelves::OversamplingFactor(sampleRate);
		rate = sampleRate * factor;
		pitchAlpha = 1. / (1. + 2.*rate*30e3*220e-12);
		resAlpha = 1. / (1. + 2.*rate*20e3*220e-12);
		routeAlpha = 1. / (1. + 2.*rate*100e3*220e-12);
		servoStep = 3.488765 * 25e-6 / (rate * 220e-12);
		// Match the low-frequency magnitude curvature of R24 with C12
		// and D4/D5, followed by R5 with C6. The interval average
		// already contributes 1/4 sample squared in the linear region.
		double clipRC = 30e3 * (18e-12 + 100e-12);
		double mixRC = 200e3 * 18e-12;
		double variance = rate * rate * (clipRC*clipRC + mixRC*mixRC);
		driveAlpha = std::min(1., 1. / (.5 + std::sqrt(variance)));
		for (int i = 0; i < 2; ++i) {
			controls[i] = ChannelControls{};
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
			auto& ctl = controls[i];
			ctl.drive.push(Drive::request(c.drive, c.driveCV), !configured);
			ctl.pitch.push(c.pitch, !configured);
			ctl.res.push(c.resonance, !configured);
			ctl.mode.push(Morph::request(c.mode, c.modeCV), !configured);
		}
		routing.push(Routing::request(frame.routing, frame.routingCV), !configured);
		for (int j = 0; j < factor; ++j) {
			double t = double(j)/factor;
			double q = topology.process(routing.at(t), routeAlpha, !configured);
			double mix = 1. - main.process(q, 2.*servoStep, !configured);
			double series = 1. - raw.process(2.*q, servoStep, !configured);
			for (int i = 0; i < 2; ++i) {
				auto& ctl = controls[i];
				double gain = ctl.gain.process(ctl.drive.at(t), 2.*servoStep/3.02, !configured, 10.);
				double fold = frame.ch[i].fold;
				if (!configured || oldGain[i] != gain || oldFold[i] != fold) {
					drives[i].setRatio(gain, (std::pow(81., fold)-1.)/80.);
					oldGain[i] = gain;
					oldFold[i] = fold;
				}
				double voltage = ctl.pitch.at(t);
				if (i == 1 && frame.shift)
					voltage += oldPitch[0] - .5*std::log2(8.*18000.);
				double pitch = ctl.cutoff.process(voltage, pitchAlpha, !configured);
				double res = ctl.resonance.process(ctl.res.at(t), resAlpha, !configured);
				if (!configured || pitch != oldPitch[i] || res != oldRes[i]) {
					filters[i].set(std::exp2(limit(pitch, -4., 15.)), res, 0., rate);
					oldPitch[i] = pitch;
					oldRes[i] = res;
				}
				double w = ctl.mode.at(t);
				filters[i].mode.set(ctl.a.process(w-1., servoStep, !configured),
					ctl.c.process(w-.02, servoStep, !configured));
			}
			configured = true;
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
