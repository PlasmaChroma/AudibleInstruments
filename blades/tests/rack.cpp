// Headless Rack SDK integration test. Link the actual built plugin.
#include "../../src/plugin.hpp"
#include <cassert>
#include <iostream>
#include <memory>
#include <limits>

int main() {
	assert(modelBlades->slug == "Blades");
	std::unique_ptr<engine::Module> m(modelBlades->createModule());
	assert(m->inputs.size() == 13 && m->params.size() == 17);
	assert(m->outputs.size() == 3 && m->lights.size() == 7);
	auto checkQuality = [&](const char* expected) {
		json_t* data = m->dataToJson();
		const char* name = json_string_value(json_object_get(data, "quality"));
		assert(name && std::string(name) == expected);
		json_decref(data);
	};
	auto select = [&](const char* name) {
		json_t* data = name ? json_pack("{s:s}", "quality", name) : json_object();
		m->dataFromJson(data);
		json_decref(data);
	};
	checkQuality("high");
	select("balanced");
	checkQuality("balanced");
	select(nullptr);
	checkQuality("high");
	select("economy");
	checkQuality("economy");
	select("unknown");
	checkQuality("high");
	// All rotary controls start at noon, including bipolar attenuverters.
	for (int i = 0; i < 16; ++i) {
		auto* q = m->paramQuantities[i];
		float midpoint = .5f * (q->minValue + q->maxValue);
		assert(std::abs(q->defaultValue - midpoint) < 1e-5f);
		assert(std::abs(m->params[i].getValue() - midpoint) < 1e-5f);
	}
	assert(m->params[16].getValue() == 0.f);
	engine::Module::ProcessArgs args{48000.f, 1.f / 48000.f, 0};
	auto run = [&](int frames) {
		for (int i = 0; i < frames; ++i) {
			m->process(args);
			++args.frame;
			for (auto& output : m->outputs)
				for (int c = 0; c < output.getChannels(); ++c)
					assert(std::isfinite(output.getVoltage(c)) && std::abs(output.getVoltage(c)) <= 12.f);
		}
	};
	for (auto& output : m->outputs)
		output.channels = 1;
	m->inputs[0].channels = 1;
	m->inputs[0].setVoltage(.25f);
	m->inputs.back().channels = 16; // Only routing CV is polyphonic.
	// Use low-pass for DC checks since the default band-pass rejects DC.
	m->params[8].setValue(0.f);
	m->params[9].setValue(0.f);
	m->params[14].setValue(0.f);
	run(3000);
	for (auto& out : m->outputs) {
		assert(out.getChannels() == 16);
		assert(out.getVoltage() > .4f);
		assert(out.getVoltage(15) == out.getVoltage());
	}
	// Patch silence into channel 2 and crossfade the voices independently.
	m->inputs[1].channels = 1;
	m->params[14].setValue(.5f);
	m->params[15].setValue(1.f);
	m->inputs.back().setVoltage(-5.f, 0);
	m->inputs.back().setVoltage(5.f, 15);
	run(12000); // Allow the resonant filter to ring down before checking silence.
	// C32 leaves a decaying state after switching to the silent channel.
	assert(std::abs(m->outputs[2].getVoltage(15)) < 1e-12f);
	assert(m->outputs[2].getVoltage() > .4f);
	assert(m->paramQuantities[1]->getUnit() == " Hz");
	m->params[16].setValue(1.f);
	assert(m->paramQuantities[1]->getUnit() == " semitones");
	m->inputs.back().channels = 1;
	run(100);
	assert(m->outputs[2].getChannels() == 1);
	assert(m->lights[6].getBrightness() == 1.f);
	assert(m->lights[0].getBrightness() > 0.f);
	// Exercise all paths at extreme settings with audio-rate CV.
	for (auto& param : m->paramQuantities)
		m->params[param->paramId].setValue(param->maxValue);
	for (auto& input : m->inputs)
		input.channels = 16;
	for (int i = 0; i < 8192; ++i) {
		int k = 1;
		for (auto& input : m->inputs) {
			for (int c = 0; c < 16; ++c)
				input.setVoltage(10.f * std::sin(.014f * k * i + c), c);
			++k;
		}
		run(1);
	}
	// Switch a running polyphonic patch and verify it returns to High.
	for (float rate : {44100.f, 48000.f, 88200.f, 96000.f, 192000.f}) {
		args.sampleRate = rate;
		args.sampleTime = 1.f/rate;
		m->onSampleRateChange({rate, args.sampleTime});
		for (auto& param : m->paramQuantities)
			m->params[param->paramId].setValue(param->defaultValue);
		for (auto& input : m->inputs)
			input.channels = 0;
		m->inputs[0].channels = 16;
		float initial = 0.f;
		int index = 0;
		for (auto name : {"high", "balanced", "economy", "high"}) {
			select(name);
			checkQuality(name);
			double energy = 0.;
			for (int i = 0; i < 2048; ++i) {
				for (int c = 0; c < 16; ++c)
					m->inputs[0].setVoltage(5.f*std::sin(.16f*i + c), c);
				run(1);
				if (i >= 1024)
					energy += std::abs(m->outputs[2].getVoltage());
			}
			assert(energy > 1.);
			if (!index)
				initial = energy;
			else if (rate < 176400.f && index < 3)
				assert(std::abs(energy-initial) > .001);
			++index;
		}
	}
	// Compare an overloaded voice with an explicitly bounded reference.
	// Exercise normal, fractional and native processing, then check recovery.
	for (auto quality : {"high", "balanced", "economy"}) {
		select(quality);
		args.sampleRate = 96000.f;
		args.sampleTime = 1.f / args.sampleRate;
		m->onSampleRateChange({args.sampleRate, args.sampleTime});
		for (int k : {10, 11, 12, 13, 15})
			m->params[k].setValue(.75f);
		for (auto& input : m->inputs)
			input.channels = 2;
		const float big = std::numeric_limits<float>::max();
		const float inf = std::numeric_limits<float>::infinity();
		const float bad[] = {big, -big, inf, -inf, std::numeric_limits<float>::quiet_NaN(), 18.f, -18.f};
		const float safe[] = {12.f, -12.f, 0.f, 0.f, 0.f, 12.f, -12.f};
		double energy = 0.;
		for (int i = 0; i < 8192; ++i) {
			for (int k = 0; k < 13; ++k) {
				int j = (i / 13 + k) % 7;
				float v = k < 2 ? 2.f * std::sin(.08f*i) : 0.f;
				m->inputs[k].setVoltage(i < 2048 ? bad[j] : v, 0);
				m->inputs[k].setVoltage(i < 2048 ? safe[j] : v, 1);
			}
			run(1);
			for (auto& output : m->outputs) {
				assert(output.getVoltage(0) == output.getVoltage(1));
				if (i >= 6144)
					energy += std::abs(output.getVoltage(0));
			}
		}
		assert(energy > 1.);
	}
	// A rate change must discard the old audio and feedback history.
	m->onSampleRateChange({96000.f, 1.f / 96000.f});
	args.sampleRate = 96000.f;
	args.sampleTime = 1.f / args.sampleRate;
	for (auto& param : m->paramQuantities)
		m->params[param->paramId].setValue(param->defaultValue);
	for (auto& input : m->inputs)
		input.channels = 0;
	m->inputs[0].setVoltage(0.f);
	m->inputs[1].setVoltage(0.f);
	run(64);
	for (auto& output : m->outputs)
		assert(output.getChannels() == 1 && output.getVoltage() == 0.f);
	std::cout << "Rack defaults, port normals, polyphony, lights and modulation passed\n";
}
