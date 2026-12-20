#include "plugin.hpp"
#include <atomic>
#include <cmath>
#include "Blades/engine.hpp"

struct Blades : Module {
	enum ParamId {
		ENUMS(FREQ_PARAM, 2),
		ENUMS(RESO_PARAM, 2),
		ENUMS(DRIVE_PARAM, 2),
		ENUMS(FOLD_PARAM, 2),
		ENUMS(MODE_PARAM, 2),
		ENUMS(FM_AMOUNT_PARAM, 2),
		ENUMS(RESO_AMOUNT_PARAM, 2),
		ROUTING_PARAM, ROUTING_AMOUNT_PARAM, SHIFT_PARAM, PARAMS_LEN
	};
	enum InputId {
		ENUMS(IN_INPUT, 2),
		ENUMS(VOCT_INPUT, 2),
		ENUMS(FM_INPUT, 2),
		ENUMS(RESO_INPUT, 2),
		ENUMS(DRIVE_INPUT, 2),
		ENUMS(MODE_INPUT, 2),
		ROUTING_INPUT, INPUTS_LEN
	};
	enum OutputId { ENUMS(OUT_OUTPUT, 2), MAIN_OUTPUT, OUTPUTS_LEN };
	enum LightId { ENUMS(LEVEL_LIGHT, 6), SHIFT_LIGHT, LIGHTS_LEN };

	struct CutoffQuantity : ParamQuantity {
		bool relative() {
			return paramId == FREQ_PARAM + 1 && module->params[SHIFT_PARAM].getValue() > .5f;
		}
		float getDisplayValue() override {
			return relative() ? 12.f * (getValue() - getDefaultValue()) : ParamQuantity::getDisplayValue();
		}
		void setDisplayValue(float value) override {
			if (relative())
				setValue(getDefaultValue() + value / 12.f);
			else
				ParamQuantity::setDisplayValue(value);
		}
		std::string getUnit() override {
			return relative() ? " semitones" : " Hz";
		}
	};

	blades::Engine voices[PORT_MAX_CHANNELS];
	// Voices born together can share controls until a CV cable splits them.
	int leader[PORT_MAX_CHANNELS] = {};
	bool shareTuning = true;
	int commonFrames = 0;
	blades::ControlStep steps[blades::maxSteps];
	int active = 0;
	using Quality = blades::Quality;
	std::atomic<Quality> quality{Quality::High};
	Quality running = Quality::High;
	float fade = 1.f;

	json_t* dataToJson() override {
		auto selected = quality.load();
		const char* name = selected == Quality::Balanced ? "balanced"
			: selected == Quality::Economy ? "economy" : "high";
		return json_pack("{s:s}", "quality", name);
	}

	void dataFromJson(json_t* root) override {
		const char* name = json_string_value(json_object_get(root, "quality"));
		quality.store(name && std::string(name) == "balanced" ? Quality::Balanced
			: name && std::string(name) == "economy" ? Quality::Economy : Quality::High);
	}

	Blades() {
		config(PARAMS_LEN, INPUTS_LEN, OUTPUTS_LEN, LIGHTS_LEN);
		for (int i = 0; i < 2; ++i) {
			std::string label = string::f("Filter %d ", i + 1);
			configParam<CutoffQuantity>(FREQ_PARAM + i, std::log2(8.f), std::log2(18000.f),
				.5f * std::log2(8.f * 18000.f), label + "cutoff", " Hz", 2.f);
			configParam(RESO_PARAM + i, 0.f, 1.f, .5f, label + "resonance", "%", 0.f, 100.f);
			configParam(DRIVE_PARAM + i, 0.f, 1.f, .5f, label + "drive", "%", 0.f, 100.f);
			configParam(FOLD_PARAM + i, 0.f, 1.f, .5f, label + "response (soft clip to fold)", "%", 0.f, 100.f);
			configParam(MODE_PARAM + i, 0.f, 1.f, .5f, label + "mode (LP / BP / HP)", "%", 0.f, 100.f);
			configParam(FM_AMOUNT_PARAM + i, -1.f, 1.f, 0.f, label + "FM amount", "%", 0.f, 100.f);
			configParam(RESO_AMOUNT_PARAM + i, -1.f, 1.f, 0.f, label + "resonance CV amount", "%", 0.f, 100.f);
			configInput(IN_INPUT + i, label + "signal");
			configInput(VOCT_INPUT + i, label + "V/oct");
			configInput(FM_INPUT + i, label + "frequency CV");
			configInput(RESO_INPUT + i, label + "resonance CV");
			configInput(DRIVE_INPUT + i, label + "drive CV");
			configInput(MODE_INPUT + i, label + "mode CV");
			configOutput(OUT_OUTPUT + i, label + "signal");
			configLight(LEVEL_LIGHT + 3 * i, label + "input level");
			configBypass(IN_INPUT + i, OUT_OUTPUT + i);
		}
		configSwitch(SHIFT_PARAM, 0.f, 1.f, 0.f, "Filter 2 cutoff", {"Independent", "Relative to filter 1"});
		configParam(ROUTING_PARAM, 0.f, 1.f, .5f, "Routing (single / parallel / series)", "%", 0.f, 100.f);
		configParam(ROUTING_AMOUNT_PARAM, -1.f, 1.f, 0.f, "Routing CV amount", "%", 0.f, 100.f);
		configInput(ROUTING_INPUT, "Routing CV");
		configOutput(MAIN_OUTPUT, "Main");
		configBypass(IN_INPUT, MAIN_OUTPUT);
	}

	void onSampleRateChange(const SampleRateChangeEvent&) override {
		active = 0;
	}

	void onReset(const ResetEvent& e) override {
		Module::onReset(e);
		active = 0;
	}

	// Protect the Rack boundary before interpolation and after resampling.
	// Invalid samples represent silence, including on a patched normal.
	static float portVoltage(float v) {
		return std::isfinite(v) ? std::max(-12.f, std::min(12.f, v)) : 0.f;
	}

	void groupVoices(int channels, int mixChannels, int tuningChannels, float sampleRate) {
		if (active <= 1)
			shareTuning = true;
		if (mixChannels > 1 || (shareTuning && tuningChannels > 1)) {
			for (int c = 1; c < std::min(active, channels); ++c) {
				if (leader[c] != c) {
					if (shareTuning)
						voices[c].detachTuning(voices[leader[c]]);
					if (mixChannels > 1) {
						voices[c].detachMix(voices[leader[c]]);
						leader[c] = c;
					}
				}
			}
			shareTuning = tuningChannels == 1;
		}
		for (int c = active; c < channels; ++c) {
			voices[c].init(sampleRate, running);
			leader[c] = mixChannels == 1 ? active : c;
		}

		// Allow groups to reunite after a cable change. Never merge two
		// different fractional clocks or replace a lagging control state.
		if (channels != active || mixChannels > 1 || tuningChannels > 1)
			commonFrames = 0;
		else if (channels > 1 && (!shareTuning || leader[channels-1] != 0) && ++commonFrames >= 64) {
			commonFrames = 0;
			for (int c = 1; c < channels; ++c) {
				if (leader[c] == c && !voices[c].sameMix(voices[0]))
					return;
				if ((!shareTuning || leader[c] == c) && !voices[c].sameTuning(voices[0]))
					return;
			}
			for (int c = 1; c < channels; ++c)
				leader[c] = 0;
			shareTuning = true;
		}
	}

	void process(const ProcessArgs& args) override {
		// Fade through silence when the circuit clock changes. Avoid
		// running two complete engines during a polyphonic transition.
		Quality selected = quality.load();
		if (!active) {
			running = selected;
			fade = 1.f;
		}
		else if (selected != running && blades::conversionFor(args.sampleRate, selected)
				!= blades::conversionFor(args.sampleRate, running)) {
			fade = std::max(0.f, fade - 500.f * args.sampleTime);
			if (fade == 0.f) {
				running = selected;
				active = 0;
			}
		}
		else if (fade < 1.f)
			fade = std::min(1.f, fade + 500.f * args.sampleTime);

		int tuningChannels = 1, mixChannels = 1;
		for (int i = VOCT_INPUT; i < DRIVE_INPUT; ++i)
			tuningChannels = std::max(tuningChannels, inputs[i].getChannels());
		for (int i = DRIVE_INPUT; i < INPUTS_LEN; ++i)
			mixChannels = std::max(mixChannels, inputs[i].getChannels());
		int cvChannels = std::max(tuningChannels, mixChannels);
		int channels = std::max(cvChannels, std::max(inputs[IN_INPUT].getChannels(), inputs[IN_INPUT+1].getChannels()));
		groupVoices(channels, mixChannels, tuningChannels, args.sampleRate);
		active = channels;
		for (auto& port : outputs)
			port.setChannels(channels);

		blades::Frame frame;
		frame.patched = inputs[IN_INPUT + 1].isConnected();
		frame.shift = params[SHIFT_PARAM].getValue() > .5f;
		double levels[2] = {};
		auto readControls = [&](int c) {
			for (int i = 0; i < 2; ++i) {
				auto& ch = frame.ch[i];
				ch.pitch = params[FREQ_PARAM + i].getValue() + portVoltage(inputs[VOCT_INPUT + i].getPolyVoltage(c))
					+ blades::fmAmount(params[FM_AMOUNT_PARAM + i].getValue()) * portVoltage(inputs[FM_INPUT + i].getPolyVoltage(c));
				ch.drive = params[DRIVE_PARAM + i].getValue();
				ch.driveCV = portVoltage(inputs[DRIVE_INPUT + i].getNormalPolyVoltage(5.f / 2.2f, c));
				ch.fold = params[FOLD_PARAM + i].getValue();
				ch.resonance = blades::resonancePort(params[RESO_PARAM + i].getValue(),
					params[RESO_AMOUNT_PARAM + i].getValue() * portVoltage(inputs[RESO_INPUT + i].getPolyVoltage(c)));
				ch.mode = params[MODE_PARAM + i].getValue();
				ch.modeCV = portVoltage(inputs[MODE_INPUT + i].getPolyVoltage(c));
			}
			frame.routing = params[ROUTING_PARAM].getValue();
			frame.routingCV = params[ROUTING_AMOUNT_PARAM].getValue() * portVoltage(inputs[ROUTING_INPUT].getPolyVoltage(c));
		};
		if (cvChannels == 1)
			readControls(0);
		for (int c = 0; c < channels; ++c) {
			if (cvChannels > 1)
				readControls(c);
			for (int i = 0; i < 2; ++i)
				frame.ch[i].audio = portVoltage(inputs[IN_INPUT + i].getPolyVoltage(c));
			bool share = c+1 < channels && leader[c+1] == c;
			auto out = leader[c] == c ? voices[c].process(frame, share ? steps : nullptr)
				: shareTuning ? voices[c].process<blades::ControlSource::Shared>(frame, steps)
				: voices[c].process<blades::ControlSource::SharedMix>(frame, steps);
			for (int i = 0; i < 2; ++i) {
				outputs[OUT_OUTPUT + i].setVoltage(portVoltage(fade * out.out[i]), c);
				levels[i] = std::max(levels[i], out.level[i]);
			}
			outputs[MAIN_OUTPUT].setVoltage(portVoltage(fade * out.main), c);
		}
		const float colors[2][3] = {{1.f, .18f, .36f}, {.12f, 1.f, .66f}};
		for (int i = 0; i < 2; ++i)
			for (int j = 0; j < 3; ++j)
				lights[LEVEL_LIGHT + 3*i + j].setBrightnessSmooth(std::min(1., levels[i] / 5.) * colors[i][j], args.sampleTime);
		lights[SHIFT_LIGHT].setBrightness(frame.shift);
	}
};

struct BladesWidget : ModuleWidget {
	void appendContextMenu(Menu* menu) override {
		auto* module = dynamic_cast<Blades*>(this->module);
		if (!module)
			return;
		menu->addChild(new MenuSeparator);
		menu->addChild(createIndexSubmenuItem("Processing quality", {"High", "Balanced", "Economy"},
			[module]() { return static_cast<int>(module->quality.load()); },
			[module](size_t index) { module->quality.store(static_cast<blades::Quality>(index)); }));
	}

	BladesWidget(Blades* module) {
		setModule(module);
		setPanel(createPanel(asset::plugin(pluginInstance, "res/Blades.svg")));

		// Centers from blades/panel/components.csv, in millimeters.
		for (int i = 0; i < 2; ++i) {
			float outer = i ? 81.762f : 9.611f;
			float fm = i ? 69.737f : 21.636f;
			float res = i ? 57.712f : 33.661f;
			float screw = i ? 83.658f : 7.615f;
			addChild(createWidgetCentered<ScrewSilver>(mm2px(Vec(screw, 3.122f))));
			addChild(createWidgetCentered<ScrewSilver>(mm2px(Vec(screw, 125.37f))));
			addParam(createParamCentered<Rogan2PSWhite>(mm2px(Vec(outer, 20.736f)), module, Blades::DRIVE_PARAM + i));
			addParam(createParamCentered<Rogan2PSWhite>(mm2px(Vec(res, 18.789f)), module, Blades::RESO_PARAM + i));
			addParam(createParamCentered<Trimpot>(mm2px(Vec(outer, 39.996f)), module, Blades::FOLD_PARAM + i));
			addParam(createParamCentered<Rogan3PSWhite>(mm2px(Vec(i ? 63.45f : 27.924f, 43.838f)), module, Blades::FREQ_PARAM + i));
			addParam(createParamCentered<Rogan2PSWhite>(mm2px(Vec(outer, 60.654f)), module, Blades::MODE_PARAM + i));
			addParam(createParamCentered<Trimpot>(mm2px(Vec(fm, 80.563f)), module, Blades::FM_AMOUNT_PARAM + i));
			addParam(createParamCentered<Trimpot>(mm2px(Vec(res, 80.563f)), module, Blades::RESO_AMOUNT_PARAM + i));
			addChild(createLightCentered<MediumLight<RedGreenBlueLight>>(mm2px(Vec(i ? 70.087f : 21.287f, 14.648f)), module, Blades::LEVEL_LIGHT + i*3));
			addInput(createInputCentered<PJ301MPort>(mm2px(Vec(outer, 81.86f)), module, Blades::MODE_INPUT + i));
			addInput(createInputCentered<PJ301MPort>(mm2px(Vec(outer, 96.43f)), module, Blades::DRIVE_INPUT + i));
			addInput(createInputCentered<PJ301MPort>(mm2px(Vec(fm, 96.43f)), module, Blades::FM_INPUT + i));
			addInput(createInputCentered<PJ301MPort>(mm2px(Vec(res, 96.43f)), module, Blades::RESO_INPUT + i));
			addInput(createInputCentered<PJ301MPort>(mm2px(Vec(outer, 111.f)), module, Blades::IN_INPUT + i));
			addInput(createInputCentered<PJ301MPort>(mm2px(Vec(fm, 111.f)), module, Blades::VOCT_INPUT + i));
			addOutput(createOutputCentered<PJ301MPort>(mm2px(Vec(res, 111.f)), module, Blades::OUT_OUTPUT + i));
		}
		addParam(createLightParamCentered<VCVLightLatch<LargeLight<GreenLight>>>(mm2px(Vec(45.687f, 34.307f)), module, Blades::SHIFT_PARAM, Blades::SHIFT_LIGHT));
		addParam(createParamCentered<Rogan2PSWhite>(mm2px(Vec(45.687f, 60.654f)), module, Blades::ROUTING_PARAM));
		addParam(createParamCentered<Trimpot>(mm2px(Vec(45.687f, 80.563f)), module, Blades::ROUTING_AMOUNT_PARAM));
		addInput(createInputCentered<PJ301MPort>(mm2px(Vec(45.687f, 96.43f)), module, Blades::ROUTING_INPUT));
		addOutput(createOutputCentered<PJ301MPort>(mm2px(Vec(45.687f, 111.f)), module, Blades::MAIN_OUTPUT));
	}
};

Model* modelBlades = createModel<Blades, BladesWidget>("Blades");
