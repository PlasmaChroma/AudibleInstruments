// Headless Rack probe for analysis/rack_audit.py. One mono patch per process.
#include "../../src/plugin.hpp"
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <memory>

int main(int argc, char** argv) {
	if (argc != 3)
		return 1;
	float rate = std::atof(argv[1]);
	std::unique_ptr<engine::Module> m(modelBlades->createModule());
	json_t* data = json_pack("{s:s}", "quality", argv[2]);
	m->dataFromJson(data);
	json_decref(data);
	engine::Module::ProcessArgs args{rate, 1.f/rate, 0};
	for (auto& out : m->outputs)
		out.channels = 1;
	double params[17], ports[13], result[3];
	if (std::fread(params, sizeof(params), 1, stdin) != 1)
		return 2;
	for (int i = 0; i < 17; ++i)
		m->params.at(i).setValue(params[i]);
	while (std::fread(ports, sizeof(ports), 1, stdin) == 1) {
		for (int i = 0; i < 13; ++i) {
			auto& port = m->inputs.at(i);
			port.channels = std::isfinite(ports[i]);
			port.setVoltage(port.channels ? ports[i] : 0.);
		}
		m->process(args);
		++args.frame;
		for (int i = 0; i < 3; ++i)
			result[i] = m->outputs.at(i).getVoltage();
		if (std::fwrite(result, sizeof(result), 1, stdout) != 1)
			return 3;
	}
	return std::ferror(stdin) || std::ferror(stdout);
}
