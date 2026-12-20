// SPDX-License-Identifier: GPL-3.0-or-later
// Circuit derivations and model limitations are in blades/spec/.
#pragma once
#include <algorithm>
#include <cmath>
#include "resampling.hpp"

namespace blades {

inline double limit(double x, double lo, double hi) {
	return std::max(lo, std::min(x, hi));
}

// Built when the plugin loads. All voices share these read-only tables.
struct MathData {
	double exponential[2049];
	struct Cubic { double a, b, c, d; };
	Cubic gain[768];
	MathData() {
		for (int i = 0; i <= 2048; ++i)
			exponential[i] = std::exp2((i-1536)/32.);
		double power[770];
		for (int i = 0; i < 770; ++i)
			power[i] = std::pow(i/256., 3.02);
		for (int i = 1; i < 768; ++i) {
			const double* p = power+i;
			double d = (p[2]-3.*p[1]+3.*p[0]-p[-1])/6.;
			gain[i] = {p[0], (p[1]-p[-1])*.5-d, (p[-1]-2.*p[0]+p[1])*.5, d};
		}
	}
};

static const MathData mathData;

// Round to the nearest 1/32 octave, then evaluate exp(t) for |t| <= ln(2)/64.
inline double fastExp2(double x) {
	if (!(x >= -48. && x <= 16.))
		return std::exp2(x);
	double scaled = x * 32. + 1536.;
	int i = int(scaled + .5);
	double t = (scaled - i) * (.6931471805599453/32.);
	return mathData.exponential[i] * (1. + t*(1. + t*(.5 + t*(1./6. + t/24.))));
}

inline double fastExp(double x) {
	return fastExp2(x * 1.4426950408889634);
}

// Cubic interpolation of the drive servo law. Use libm where the
// interpolation stencil crosses zero. Limit IC4D and its mirror to
// the most negative control voltage in the scope data (-0.90 V).
static constexpr double driveGainLimit = 23.101297000831593; // 10^(.90/.66)
inline double driveGain(double x) {
	if (!(x > 0.))
		return 0.;
	if (x >= 3.)
		return driveGainLimit;
	double pos = x * 256.;
	int i = int(pos);
	if (i == 0)
		return std::pow(x, 3.02);
	double t = pos - i;
	const auto& p = mathData.gain[i];
	return std::min(driveGainLimit, p.a + t*(p.b + t*(p.c + t*p.d)));
}

struct CurvePoint {
	double input, clip, fold;
};

static constexpr CurvePoint curve[] = {
#include "drive_table.inc"
};
static constexpr int last = sizeof(curve) / sizeof(curve[0]) - 1;

// Approximate charge of the opposed junctions, normalized to 100 pF
// at zero bias. The effective capacitance falls as the swing increases.
inline double charge(double b) {
	return b / (1. + .14 * std::abs(b));
}

// Exact antiderivatives of the piecewise linear drive curves.
// Initialized once when the plugin loads, shared by every voice.
struct CurveData {
	// Keep the slope and both primitives together for one segment lookup.
	struct Pair {
		double clip, fold;
	};
	struct Segment {
		Pair start, halfSlope, first, second;
	};
	Segment segments[last+1] = {};
	struct Junction {
		double clip, charge, drop;
	};
	Junction junction[last+1] = {};
	// Coarse zero-order estimate for small capacitances. This only
	// chooses a candidate segment, never the solved voltage.
	double predictorCharge[512] = {};
	CurveData() {
		for (int i = 0; i < 512; ++i)
			predictorCharge[i] = charge((i+.5)/64.);
		for (int i = 1; i <= last; ++i) {
			const auto& a = curve[i-1];
			const auto& b = curve[i];
			junction[i] = {b.clip, charge(b.clip), b.input - b.clip};
			double h = b.input - a.input;
			auto& left = segments[i-1];
			auto& right = segments[i];
			left.halfSlope = {(.5/h)*(b.clip-a.clip), (.5/h)*(b.fold-a.fold)};
			right.start = {b.clip, b.fold};
			right.first = {left.first.clip + .5*h*(a.clip+b.clip),
				left.first.fold + .5*h*(a.fold+b.fold)};
			right.second = {left.second.clip + h*(left.first.clip + h*(2.*a.clip+b.clip)/6.),
				left.second.fold + h*(left.first.fold + h*(2.*a.fold+b.fold)/6.)};
		}
		// The tail grid starts at 8 V. Its smallest step is over 1/16 V.
		int tailIndex = 1024;
		for (int j = 0; j < 120*16; ++j) {
			while (curve[tailIndex+1].input <= 8.+j/16.)
				++tailIndex;
			tail[j] = tailIndex;
		}
		// Inverse segment estimates without junction capacitance. Compress
		// k to put more rows near the small BP feedback coefficients.
		for (int row = 0; row < rows; ++row) {
			double k = .125*row/(rows-row);
			int i = 0;
			auto value = [k](int j) {
				return curve[j].clip + k*(curve[j].input - curve[j].clip);
			};
			for (int col = 0; col <= 256; ++col) {
				double x = col/32.;
				while (i+1 < last && value(i+1) < x)
					++i;
				index[row][col] = i + std::min(1., (x-value(i))/(value(i+1)-value(i)));
			}
		}
	}
	unsigned short tail[120*16];
	static constexpr int rows = 64;
	float index[rows][257];
	int predict(double x, double k) const {
		double y = rows*k/(k+.125);
		int row = int(y);
		int col = std::min(255, int(x*32.));
		double t = x*32.-col;
		auto interp = [&](int r) {
			return index[r][col] + t*(index[r][col+1]-index[r][col]);
		};
		double a = interp(row);
		return std::min(last-1, int(a + (y-row)*(interp(row+1)-a)));
	}
};

static const CurveData areas;

struct Drive {
	double clipWeight = 0., foldWeight = 0., gain = 0.;
	struct Endpoint {
		double value, first, second;
	};
	Endpoint prior = {};
	double previous = 0., carry = 0., lastFold = -1.;

	void set(double drive, double fold, double cv) {
		// Loaded R17 wiper and IC4A servo. R27, R41 and the 5k control
		// input make the signal cell see 3.02 times the servo voltage.
		setRatio(request(drive, cv), fold);
	}

	static double request(double drive, double cv) {
		return 100. * drive / (62. + 10. * drive * (1. - drive)) + cv / 5. - .01;
	}

	void setRatio(double ratio, double fold) {
		gain = driveGain(ratio);
		setFold(fold);
	}

	void setFold(double fold) {
		if (fold == lastFold)
			return;
		lastFold = fold;
		// R80's wiper is grounded. fold is electrical travel.
		double upper = 10. * (1. - fold);
		double lower = 10. * fold;
		clipWeight = 200. * upper / (30. * 62. + (30. + 62.) * upper);
		foldWeight = 200. * lower / (5.1 * 5.1 + 10.2 * lower);
		// Reweight the start of the new interval. The completed interval
		// in carry keeps the fold setting that produced it.
		prior = endpoint(previous);
	}

	Endpoint endpoint(double x) const {
		double mag = std::abs(x);
		int i;
		if (mag < 8.)
			i = int(mag*128.);
		else if (mag >= 128.)
			i = last; // Constant extension, zero slope.
		else {
			i = areas.tail[int((mag-8.)*16.)];
			if (curve[i+1].input <= mag)
				++i;
		}
		const auto& s = areas.segments[i];
		auto mix = [&](const CurveData::Pair& p) {
			return clipWeight*p.clip + foldWeight*p.fold;
		};
		double dx = mag - curve[i].input;
		double y = mix(s.start), rise = dx*mix(s.halfSlope);
		double base = mix(s.first);
		double first = base + dx*(y + rise);
		double second = mix(s.second) + dx*(base + dx*(.5*y + rise/3.));
		// The transfer and second primitive are odd. The first is even.
		return x < 0. ? Endpoint{-y-2.*rise, first, -second} : Endpoint{y+2.*rise, first, second};
	}

	double process(double input) const {
		return endpoint(input * gain).value;
	}

	double average(double input) {
		double x = input * gain, d = x - previous;
		Endpoint next = endpoint(x);
		double left, right;
		// Integrate the transfer against (1-t) and t along this interval.
		// For tiny steps interpolate the endpoints to avoid cancellation.
		if (std::abs(d) < 5e-5*(1. + std::abs(previous))) {
			left = (2.*prior.value + next.value)/6.;
			right = (prior.value + 2.*next.value)/6.;
		}
		else {
			double inv = 1./d;
			double mid = (next.second - prior.second)*inv;
			left = (mid - prior.first)*inv;
			right = (next.first - mid)*inv;
		}
		double result = carry + left;
		carry = right;
		previous = x;
		prior = next;
		return result;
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
		const auto& p = areas.junction[i];
		return p.clip + cap * p.charge + k * p.drop;
	};
	int lo = 0, hi = last;
	// Predict only the interval. Check its boundaries using the original
	// residual, then try the adjacent interval or bisect the remaining range.
	if (x < 8. && k >= 0. && k <= 2.) {
		double pos;
		if (cap < .025)
			pos = x - cap * areas.predictorCharge[int(x*64.)];
		else {
			double d = 1. + cap - .14*x;
			pos = 2.*x/(d + std::sqrt(d*d + .56*x));
		}
		// Below the knee the table is nearly linear with 128 steps/V.
		int i = pos < 2.75 ? int(pos*128.) : areas.predict(pos, k);
		double a = residual(i), b = residual(i+1);
		if (x >= a && (x <= b || i == last-1)) {
			double t = std::min(1., (x - a)/(b - a));
			return std::copysign(areas.junction[i].clip + t*(areas.junction[i+1].clip - areas.junction[i].clip), u);
		}
		else if (x < a) {
			hi = i;
			if (i > 0 && residual(i-1) <= x)
				lo = i-1;
		}
		else {
			lo = i+1;
			if (lo < last && residual(lo+1) >= x)
				hi = lo+1;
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

// The output feedback coefficient depends only on internal sample rate.
// Directly index the enclosing segment for the common oversampling rates.
inline double outputCoefficient(double rate) {
	return 1. / (1. + 2. * rate * 120e3 * (18e-12 + 50e-12));
}

struct OutputIndex {
	static constexpr int count = 9;
	double rates[count] = {44100., 48000., 88200., 96000., 120000., 132300., 144000., 176400., 192000.};
	struct Entry {
		double start, clip, slope;
	};
	struct Grid {
		unsigned short index[4096];
		Entry entries[last+1];
	};
	Grid grid[count];
	OutputIndex() {
		for (int r = 0; r < count; ++r) {
			double k = 2. * outputCoefficient(rates[r]);
			auto voltage = [k](int i) {
				return curve[i].clip + k*(curve[i].input - curve[i].clip);
			};
			auto& table = grid[r];
			for (int j = 0; j < last; ++j) {
				double x = voltage(j);
				double slope = (curve[j+1].clip - curve[j].clip)/(voltage(j+1) - x);
				table.entries[j] = {x, curve[j].clip, slope};
			}
			table.entries[last] = {voltage(last), curve[last].clip, 0.};
			int i = 0;
			for (int j = 0; j < 4096; ++j) {
				while (i+1 < last && table.entries[i+1].start <= j/512.)
					++i;
				table.index[j] = i;
			}
		}
	}
	const Grid* find(double rate) const {
		for (int r = 0; r < count; ++r)
			if (rates[r] == rate)
				return &grid[r];
		return nullptr;
	}
};

static const OutputIndex outputIndex;

inline double outputLimiter(double u, double k, const OutputIndex::Grid* grid) {
	double x = std::abs(u);
	if (x < 1.)
		return u;
	if (!grid || !(x < 8.))
		return limiter(u, k);
	// The buckets are narrower than the smallest segment voltage
	// at these rates. At most one forward correction is needed.
	int i = grid->index[int(512.*x)];
	const auto* point = &grid->entries[i];
	point += x > point[1].start;
	return std::copysign(point->clip + (x-point->start)*point->slope, u);
}

// scale * tan(a/scale) through degree 11 at normal oversampling rates.
inline double prewarp(double a, double scale2) {
	double t = a*a/scale2;
	if (t > .11) {
		double scale = std::sqrt(scale2);
		return scale * std::tan(a/scale);
	}
	return a * (1. + t*(1./3. + t*(2./15. + t*(17./315. + t*(62./2835. + t*1382./155925.)))));
}

// Only these values depend solely on controls. Integrators, limiter
// histories and the oscillator seed transition belong to each voice.
struct FilterSettings {
	double g = 0., inv = 1., cap = 0.;
	Morph mode;
	bool oscillating = false, single = false;
};

struct Filter : FilterSettings {
	double zBP = 0., zLP = 0., meanBP = 0., meanLP = 0.;
	double bp = 0.;
	const OutputIndex::Grid* grid = nullptr;
	double outputState = 0., outputGain = 0., outputRate = 0., lastLP = 0., lastDelta = 0.;

	void setRate(double rate) {
		outputRate = rate;
		grid = outputIndex.find(rate);
		outputGain = outputCoefficient(rate);
	}

	void follow(const FilterSettings& next) {
		if (next.cap != cap)
			zBP += (next.cap - cap) * charge(bp);
		if (next.oscillating && !oscillating)
			zBP += 1e-5;
		static_cast<FilterSettings&>(*this) = next;
	}

	void set(double hz, double resonance, double morph, double rate, double cv = 0.) {
		hz = limit(hz, .1, std::min(24114., rate * .42));
		double omega = 2. * 3.141592653589793 * hz;
		// D21/D24 shunt the BP input. Preserve voltage across tuning changes.
		double next = omega * 30e3 * 100e-12;
		zBP += (next - cap) * charge(bp);
		cap = next;
		// One trapezoidal step suffices with 96 samples per cycle and
		// positive damping margin. Keep both steps near self-oscillation.
		single = hz * 96. <= rate && resonance < .75;
		g = prewarp((single ? .5 : .25)*omega/rate, 1. + .68*cap);
		// R142 returns twice the VCA gain. R122 adds positive feedback.
		double damping = 2. * fastExp(-3.488765 * std::max(0., resonance)) - .1;
		// First-order phase lag of IC14A/B/D at the BP crossing. The
		// summing amp has noise gain 3.1, the integrators approach unity.
		damping -= hz / 16e6 * (4.1 + .69/(1.+cap));
		inv = 1. / (1. + g * (g + damping));
		mode = Morph(morph, cv);
		// R153 sees C86 in parallel with four 200 pF junctions in series.
		if (rate != outputRate)
			setRate(rate);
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
		double y = integrate(x);
		meanBP = bp;
		meanLP = lastLP;
		if (!single) {
			// Hold the drive voltage and average both taps before decimation.
			y = .5*(y + integrate(x));
			meanBP = .5*(meanBP + bp);
			meanLP = .5*(meanLP + lastLP);
		}
		double out = outputLimiter(outputState + outputGain * (y * (60. / 62.) - outputState),
			2. * outputGain, grid);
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
struct Weights {
	double w[6];
	Weights(double t = 0.) {
		double a = (t+2.)*(t+1.), b = t*(t-1.), c = (t-2.)*(t-3.);
		w[0] = -b*c*(t+1.)/120.;
		w[1] = b*c*(t+2.)/24.;
		w[2] = -a*c*(t-1.)/12.;
		w[3] = a*c*t/12.;
		w[4] = -a*b*(t-3.)/24.;
		w[5] = a*b*(t-2.)/120.;
	}
};

// Fixed conversion visits up to 80 fractional phases. The integer
// converters use at most 15 ticks, with one common bank per factor.
static constexpr int maxSteps = 15;
struct PhaseBank {
	Weights fixed88[80], fixed96[3], integer[maxSteps*(maxSteps+1)/2];
	PhaseBank() {
		for (int i = 0; i < 80; ++i)
			fixed88[i] = Weights(.5 + i/80.);
		for (int i = 0; i < 3; ++i)
			fixed96[i] = Weights(.5 + i/3.);
		for (int n = 1; n <= maxSteps; ++n)
			for (int j = 0; j < n; ++j)
				integer[n*(n-1)/2+j] = Weights(double(j)/n);
	}
};
static const PhaseBank phases;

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

	double at(const Weights& phase) const {
		if (!pending)
			return x[5];
		// The integer phase lands exactly on the third tap.
		if (phase.w[2] == 1.)
			return x[2];
		const double* w = phase.w;
		return (w[0]*x[0] + w[1]*x[1]) + (w[2]*x[2] + w[3]*x[3]) + (w[4]*x[4] + w[5]*x[5]);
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
		double decay = fastExp(-step*t);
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

struct FixedState {
	History<16> input[2];
	History<24> output[3];
	Frame delay[6];
	int phase = 0, cursor = 0;
};

// SharedMix leaves pitch, resonance and SHIFT local to each voice.
enum class ControlSource { Local, Shared, SharedMix };

// One entry per internal audio tick, consumed in the same host frame.
struct ControlStep {
	FilterSettings filter[2];
	double gain[2], fold[2], mix, series;
};

// Run the three identical output filter cascades together. The Shelves
// section template can use the same coefficients for all three outputs.
struct OutputTaps {
	double a, b, main;
	OutputTaps(double x = 0.) : a(x), b(x), main(x) {}
	OutputTaps(double a, double b, double main) : a(a), b(b), main(main) {}
	OutputTaps& operator+=(OutputTaps x) {
		a += x.a;
		b += x.b;
		main += x.main;
		return *this;
	}
	OutputTaps& operator-=(OutputTaps x) {
		a -= x.a;
		b -= x.b;
		main -= x.main;
		return *this;
	}
	friend OutputTaps operator*(double gain, OutputTaps x) {
		return {gain*x.a, gain*x.b, gain*x.main};
	}
};

struct Engine {
	Conversion conversion = Conversion::Normal;
	const FixedBank* bank = nullptr;
	const Weights* weights = nullptr;
	FixedState fixed;
	int factor = 1;
	double rate = 0., driveAlpha = 0.;
	Drive drives[2];
	ChannelControls controls[2];
	Control routing;
	Pole topology;
	double driveLead = 0.;
	double advance = 0., curvature = 0.;
	double tapAllpass = 0., tapState = 0., previousTap = 0., inverterLag = 0.;
	double mixerAlpha = 0., normalState = 0., mainState = 0.;
	Servo raw, main;
	double pitchAlpha = 0., resAlpha = 0., routeAlpha = 0., servoStep = 0.;
	double oldPitch[2] = {}, oldRes[2] = {}, oldGain[2] = {}, oldFold[2] = {};
	bool configured = false, secondActive = false;
	double driven[2] = {};
	Filter filters[2];
	RateFilter<shelves::UpsamplingAAFilter<double>> up[2];
	RateFilter<shelves::DownsamplingAAFilter<OutputTaps>> down;

	void init(double sampleRate, Quality quality = Quality::High) {
		conversion = conversionFor(sampleRate, quality);
		configured = secondActive = false;
		routing = Control{};
		factor = shelves::OversamplingFactor(sampleRate);
		if (conversion == Conversion::Double)
			factor = 2;
		else if (conversion == Conversion::Native)
			factor = 1;
		rate = sampleRate * factor;
		weights = phases.integer + factor*(factor-1)/2;
		if (conversion == Conversion::Fixed) {
			bank = sampleRate == 88200. ? &fixed88 : &fixed96;
			weights = sampleRate == 88200. ? phases.fixed88 : phases.fixed96;
			fixed = FixedState{};
			rate = 144000.;
		}
		pitchAlpha = 1. / (1. + 2.*rate*30e3*220e-12);
		resAlpha = 1. / (1. + 2.*rate*20e3*220e-12);
		routeAlpha = 1. / (1. + 2.*rate*100e3*220e-12);
		servoStep = 3.488765 * 25e-6 / (rate * 220e-12);
		// Match the low-frequency magnitude curvature of R24 with C12
		// and D4/D5, followed by R5 with C6. The triangular average
		// linearizes to [1,4,1]/6 with variance 1/3 sample squared.
		double clipRC = 30e3 * (18e-12 + 100e-12);
		double mixRC = 200e3 * 18e-12;
		double variance = rate * rate * (clipRC*clipRC + mixRC*mixRC);
		driveAlpha = 1. / (.5 + std::sqrt(std::max(.25, variance - 1./12.)));
		// Below ~114 kHz the average alone rolls off faster than both RCs.
		// A two-tap lead restores k*(1+k) of the excess variance.
		driveLead = std::sqrt(.25 + std::max(0., 1./3. - variance)) - .5;

		// Relative phase matters where the raw and filtered signals cancel.
		// Subtract the drive delay already realized above
		// from the 7.90 us effective delay inferred from the AC sweep.
		double driveDelay = 1. / driveAlpha - driveLead;
		double samples = std::max(0., rate * 7.90e-6 - driveDelay);
		advance = std::max(0., driveDelay - rate * 7.90e-6);
		// At native 44.1/48 kHz the shortfall approaches half a sample.
		// Include the second difference of the quadratic extrapolant.
		curvature = rate < 64000. ? .5*advance*(1. + advance) : 0.;
		tapAllpass = (1. - samples) / (1. + samples);
		// IC9A has a noise gain of two. C33 and C32 each shunt 62k.
		inverterLag = rate * 2. / (2. * 3.141592653589793 * 16e6);
		mixerAlpha = 1. / (1. + 2.*rate*62e3*18e-12);
		tapState = previousTap = normalState = mainState = 0.;
		for (int i = 0; i < 2; ++i) {
			controls[i] = ChannelControls{};
			filters[i] = Filter{};
			filters[i].setRate(rate);
			driven[i] = 0.;
			drives[i] = Drive{};
			up[i].init(sampleRate, true, conversion);
		}
		down.init(sampleRate, false, conversion);
	}

	double channel(int i, Drive& drive, double x) {
		double delta = drive.average(x) - driven[i];
		driven[i] += driveAlpha * delta;
		return filters[i].process(driven[i] + driveLead * delta);
	}

	double mixer(double input, double& state) {
		double out = state + mixerAlpha * (input - state);
		state = 2.*out - state;
		return out;
	}

	double normalInput(double x, double a, double series) {
		// A first-order allpass delays only the tap feeding filter 2.
		// IC9A inverts the tap before IC4B subtracts its undelayed
		// fraction. The small differential term survives at series = 0.
		double tap = a, correction = 0.;
		if (advance > 0.) {
			// Reuse the idle allpass state for the preceding difference.
			double diff = a - previousTap;
			correction = advance*diff + curvature*(diff - tapState);
			tapState = diff;
		}
		else {
			tap = tapState + tapAllpass * a;
			tapState = a - tapAllpass * tap;
		}
		double feed = x + series * (tap + correction - x) + (1. - series)*inverterLag*(previousTap - tap);
		previousTap = tap;
		return mixer(feed, normalState) * (30. / 31.); // R194 into R34
	}

	// When a polyphonic CV is connected, detach before any voice advances.
	// The fixed-rate input delay and audio history always run independently.
	void detachTuning(const Engine& leader) {
		for (int i = 0; i < 2; ++i) {
			controls[i].pitch = leader.controls[i].pitch;
			controls[i].res = leader.controls[i].res;
			controls[i].cutoff = leader.controls[i].cutoff;
			controls[i].resonance = leader.controls[i].resonance;
			oldPitch[i] = leader.oldPitch[i];
			oldRes[i] = leader.oldRes[i];
		}
	}

	void detachMix(const Engine& leader) {
		routing = leader.routing;
		topology = leader.topology;
		main = leader.main;
		raw = leader.raw;
		for (int i = 0; i < 2; ++i) {
			controls[i].drive = leader.controls[i].drive;
			controls[i].mode = leader.controls[i].mode;
			controls[i].a = leader.controls[i].a;
			controls[i].c = leader.controls[i].c;
			controls[i].gain = leader.controls[i].gain;
			oldGain[i] = leader.oldGain[i];
			oldFold[i] = leader.oldFold[i];
		}
	}

	// Called only after a run of common controls long enough to flush
	// the fixed delay and interpolation windows. The recursive states
	// must also agree exactly before voices can share future updates.
	bool sameMix(const Engine& other) const {
		if ((conversion == Conversion::Fixed && fixed.phase != other.fixed.phase) ||
			raw.inverse != other.raw.inverse ||
			main.inverse != other.main.inverse || topology.state != other.topology.state)
			return false;
		for (int i = 0; i < 2; ++i) {
			const auto& a = controls[i];
			const auto& b = other.controls[i];
			if (a.a.inverse != b.a.inverse || a.c.inverse != b.c.inverse ||
				a.gain.inverse != b.gain.inverse || oldGain[i] != other.oldGain[i] || oldFold[i] != other.oldFold[i])
				return false;
		}
		return true;
	}

	bool sameTuning(const Engine& other) const {
		for (int i = 0; i < 2; ++i) {
			if (controls[i].cutoff.state != other.controls[i].cutoff.state ||
				controls[i].resonance.state != other.controls[i].resonance.state ||
				oldPitch[i] != other.oldPitch[i] || oldRes[i] != other.oldRes[i])
				return false;
		}
		return true;
	}

	void tune(int i, const Weights& t, bool shift) {
		auto& ctl = controls[i];
		double voltage = ctl.pitch.at(t);
		if (i == 1 && shift)
			voltage += oldPitch[0] - .5*std::log2(8.*18000.);
		double pitch = ctl.cutoff.process(voltage, pitchAlpha, !configured);
		double res = ctl.resonance.process(ctl.res.at(t), resAlpha, !configured);
		if (!configured || pitch != oldPitch[i] || res != oldRes[i]) {
			filters[i].set(fastExp2(limit(pitch, -4., 15.)), res, 0., rate);
			oldPitch[i] = pitch;
			oldRes[i] = res;
		}
	}

	template<ControlSource source = ControlSource::Local>
	Output process(const Frame& incoming, ControlStep* steps = nullptr) {
		if (conversion == Conversion::Native)
			return render<Conversion::Native, source>(incoming, steps);
		if (conversion == Conversion::Fixed) {
			// The input FIR lags by 7.5 frames. Control::at already
			// delays by three frames, so add five and advance by 0.5.
			if (!configured)
				for (auto& f : fixed.delay)
					f = incoming;
			fixed.delay[fixed.cursor] = incoming;
			fixed.cursor = (fixed.cursor + 1) % 6;
			for (int i = 0; i < 2; ++i)
				fixed.input[i].push(incoming.ch[i].audio);
			secondActive |= incoming.ch[1].audio != 0.;
			return render<Conversion::Fixed, source>(fixed.delay[fixed.cursor], steps);
		}
		return render<Conversion::Normal, source>(incoming, steps);
	}

	template<Conversion path, ControlSource source = ControlSource::Local>
	Output render(const Frame& frame, ControlStep* steps = nullptr) {
		const bool follow = source != ControlSource::Local;
		const bool ownTuning = source != ControlSource::Shared;
		Output output;
		// An unused second jack needs no upsampling until the first input
		// sample. Keep processing after that to preserve the filter history.
		secondActive |= frame.ch[1].audio != 0.;
		for (int i = 0; i < 2; ++i) {
			const auto& c = frame.ch[i];
			auto& ctl = controls[i];
			if (!follow) {
				ctl.drive.push(Drive::request(c.drive, c.driveCV), !configured);
				ctl.mode.push(Morph::request(c.mode, c.modeCV), !configured);
			}
			if (ownTuning) {
				ctl.pitch.push(c.pitch, !configured);
				ctl.res.push(c.resonance, !configured);
			}
		}
		if (!follow)
			routing.push(Routing::request(frame.routing, frame.routingCV), !configured);
		const bool fractional = path == Conversion::Fixed;
		const bool native = path == Conversion::Native;
		int end = fractional ? bank->ticks : native ? 1 : factor;
		int step = fractional ? bank->step : 1;
		int j = fractional ? fixed.phase : 0;
		for (; j < end; j += step) {
			double mix, series;
			const Weights& t = weights[j];
			if (follow) {
				mix = steps->mix;
				series = steps->series;
				for (int i = 0; i < 2; ++i) {
					auto& drive = drives[i];
					drive.gain = steps->gain[i];
					drive.setFold(steps->fold[i]);
					if (ownTuning) {
						tune(i, t, frame.shift);
						filters[i].mode = steps->filter[i].mode;
					}
					else
						filters[i].follow(steps->filter[i]);
				}
				++steps;
			}
			else {
				double q = topology.process(routing.at(t), routeAlpha, !configured);
				mix = 1. - main.process(q, 2.*servoStep, !configured);
				series = 1. - raw.process(2.*q, servoStep, !configured);
				for (int i = 0; i < 2; ++i) {
					auto& ctl = controls[i];
					double gain = ctl.gain.process(ctl.drive.at(t), 2.*servoStep/3.02, !configured, 10.);
					double fold = frame.ch[i].fold;
					if (!configured || oldGain[i] != gain || oldFold[i] != fold) {
						double taper = configured && oldFold[i] == fold ? drives[i].lastFold : (std::pow(81., fold)-1.)/80.;
						drives[i].setRatio(gain, taper);
						oldGain[i] = gain;
						oldFold[i] = fold;
					}
					tune(i, t, frame.shift);
					double w = ctl.mode.at(t);
					filters[i].mode.set(ctl.a.process(w-1., servoStep, !configured),
						ctl.c.process(w-.02, servoStep, !configured));
				}
				if (steps) {
					steps->mix = mix;
					steps->series = series;
					for (int i = 0; i < 2; ++i) {
						steps->gain[i] = drives[i].gain;
						steps->fold[i] = drives[i].lastFold;
						steps->filter[i] = filters[i];
					}
					++steps;
				}
			}
			configured = true;
			double x, y;
			if (fractional) {
				x = fixed.input[0].read(bank->input[j]);
				y = secondActive ? fixed.input[1].read(bank->input[j]) : 0.;
			}
			else if (native) {
				x = frame.ch[0].audio;
				y = frame.ch[1].audio;
			}
			else {
				x = up[0].Process(j == 0 ? frame.ch[0].audio * factor : 0.);
				y = secondActive ? up[1].Process(j == 0 ? frame.ch[1].audio * factor : 0.) : 0.;
			}
			double a = channel(0, drives[0], x);
			// Keep the normal live even while IN 2 is patched.
			double normal = normalInput(x, a, series);
			double b = channel(1, drives[1], frame.patched ? y : normal);
			double mainOut = mixer(a + mix * (b - a), mainState);
			if (fractional) {
				fixed.output[0].push(a);
				fixed.output[1].push(b);
				fixed.output[2].push(mainOut);
			}
			else {
				OutputTaps taps(a, b, mainOut);
				if (!native)
					taps = down.Process(taps);
				output.out[0] = taps.a;
				output.out[1] = taps.b;
				output.main = taps.main;
			}
			for (int i = 0; i < 2; ++i)
				output.level[i] = std::max(output.level[i], std::abs(driven[i]));
		}
		if (fractional) {
			// Carry the integer remainder to avoid cumulative clock drift.
			fixed.phase = j - end;
			const auto& weights = bank->output[fixed.phase];
			output.out[0] = fixed.output[0].read(weights);
			output.out[1] = fixed.output[1].read(weights);
			output.main = fixed.output[2].read(weights);
		}
		return output;
	}
};

} // namespace blades
