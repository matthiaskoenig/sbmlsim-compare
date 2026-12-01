// sbmlsim-compare-cpp: the C++ path of the native benchmark of sbmlsim-compare.
//
//   sbmlsim-compare-cpp --out DIR TASK...
//
// A task is a `task.json` of `python -m sbmlsim_compare native tasks`, a directory every task
// below it. Every task is simulated with the C++ API of libroadrunner: the SBML of the task is
// loaded (LLJIT at its default optimization level, as the python path of roadrunner in
// sbmlsim-compare loads it), the values before the initialization are set as initial values,
// CVODE gets the settings of the simulation (the relative tolerance, the absolute tolerance of
// every state by its id, the steps, the step sizes, stiff), and every simulation is a reset of
// the model to its initial values and one `simulate` of the output times of the task with the
// selections of the task. The load of the first model, the loads after it and the timed
// simulation are measured as the other paths do (the median of rounds, each the median of its
// timed calls), and the measurement JSON (`path: cpp`) is written into
// `DIR/<corpus>/roadrunner/cpp/<model id>.json` with the output of every simulation.
//
// A request with changes or a steady state is not simulated: it is a measurement of the status
// `unsupported` (the harness simulates time courses).
//
// The exit code is 0 when every task was measured, 1 for a task which cannot be read and 2 for
// a bad command line.

#include <algorithm>
#include <chrono>
#include <cmath>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <map>
#include <optional>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include <sys/utsname.h>

#include <nlohmann/json.hpp>

#include "rr/rrExecutableModel.h"
#include "rr/rrRoadRunner.h"
#include "rr/rrRoadRunnerOptions.h"
#include "rr/rrVersionInfo.h"
#include "rr/Integrator.h"

using json = nlohmann::ordered_json;
namespace fs = std::filesystem;

namespace {

const char* const USAGE = "usage: sbmlsim-compare-cpp --out DIR TASK...";
const char* const TASK_SCHEMA = "nativetask/1";
const char* const TASK_FILE = "task.json";
const char* const TIMED = "timed";
const char* const ROADRUNNER_URL = "https://github.com/sys-bio/roadrunner";

double median(std::vector<double> values) {
    if (values.empty()) {
        return std::nan("");
    }
    std::sort(values.begin(), values.end());
    const size_t n = values.size();
    return n % 2 == 1 ? values[n / 2] : (values[n / 2 - 1] + values[n / 2]) / 2.0;
}

// The time of every round of a function: `warmups` untimed calls, then the median of
// `repetitions` timed calls, `rounds` times, the method of the Python benchmark.
std::vector<double> rounds(size_t repetitions, size_t warmups, size_t count,
                           const std::function<void()>& function) {
    std::vector<double> result;
    for (size_t round = 0; round < count; ++round) {
        for (size_t i = 0; i < warmups; ++i) {
            function();
        }
        std::vector<double> times;
        for (size_t i = 0; i < repetitions; ++i) {
            const auto start = std::chrono::steady_clock::now();
            function();
            const std::chrono::duration<double> elapsed = std::chrono::steady_clock::now() - start;
            times.push_back(elapsed.count());
        }
        result.push_back(median(times));
    }
    return result;
}

json timing(const std::vector<double>& values, size_t calls, size_t warmups) {
    return json{{"median", median(values)}, {"rounds", values}, {"calls", calls}, {"warmups", warmups}};
}

// A value as the measurement writes it: the shortest decimal which reads back as the double, a
// value which is not finite by its name.
json number(double value) {
    if (std::isnan(value)) {
        return "NaN";
    }
    if (std::isinf(value)) {
        return value > 0 ? "Infinity" : "-Infinity";
    }
    return value;
}

std::string now() {
    const std::time_t seconds = std::time(nullptr);
    std::tm utc{};
    gmtime_r(&seconds, &utc);
    char text[32];
    std::strftime(text, sizeof(text), "%Y-%m-%dT%H:%M:%S+00:00", &utc);
    return text;
}

std::string roadrunner_version() {
    return rr::getVersionStr(rr::VERSIONSTR_BASIC);
}

json machine() {
    utsname names{};
    uname(&names);
    std::string system = names.sysname;
    json libc = nullptr;
#ifdef __GLIBC__
    libc = "glibc";
#endif
    return json{{"system", system},
                {"release", std::string(names.release)},
                {"architecture", std::string(names.machine)},
                {"processor", std::string(names.machine)},
                {"cpus", std::max(1u, std::thread::hardware_concurrency())},
                {"libc", libc}};
}

json environment() {
    json sources = json::object();
    sources["libroadrunner"] = json{{"kind", "vcs"},
                                    {"url", ROADRUNNER_URL},
                                    {"vcs", "git"},
                                    {"commit", ROADRUNNER_COMMIT},
                                    {"requested_revision", ROADRUNNER_REVISION}};
    if (std::string(SBMLSIM_COMPARE_COMMIT).size() > 0) {
        sources["sbmlsim-compare-native"] = json{{"kind", "directory"},
                                                 {"editable", false},
                                                 {"commit", SBMLSIM_COMPARE_COMMIT},
                                                 {"dirty", SBMLSIM_COMPARE_DIRTY}};
    }
    return json{{"python", nullptr},
                {"machine", machine()},
                {"packages", {{"libroadrunner", roadrunner_version()}, {"sbmlsim-compare-native", HARNESS_VERSION}}},
                {"sources", sources}};
}

std::string engine_version() {
    return roadrunner_version() + " (git " + std::string(ROADRUNNER_COMMIT).substr(0, 8) + ")";
}

struct Status {
    std::string code = "ok";
    std::string message;
};

json status_json(const Status& status) {
    if (status.code == "ok") {
        return json{{"code", "ok"}, {"message", nullptr}, {"outcome", "ok"}};
    }
    const std::string outcome = status.code == "unsupported" ? "unsupported" : "error";
    return json{{"code", status.code}, {"message", status.message}, {"outcome", outcome}};
}

struct Measured {
    Status status;
    json timings = json::object();
    json outputs = json::object();
};

std::string read_text(const fs::path& path) {
    std::ifstream stream(path, std::ios::binary);
    if (!stream) {
        throw std::runtime_error(path.string() + ": cannot be read");
    }
    std::ostringstream text;
    text << stream.rdbuf();
    return text.str();
}

// The reason a request is not simulated by the harness, empty for one which is.
std::string unsupported(const json& request) {
    if (!request.at("changes").empty()) {
        return "the C++ harness simulates time courses without changes";
    }
    if (!request.at("steady_state").is_null() ||
        (request.contains("steady_state_after") && !request.at("steady_state_after").is_null())) {
        return "the C++ harness simulates time courses without a steady state";
    }
    return "";
}

rr::LoadSBMLOptions load_options() {
    rr::LoadSBMLOptions options;
    options.setLLVMBackend(rr::LoadSBMLOptions::LLJIT);
    options.setLLJitOptimizationLevel(rr::LoadSBMLOptions::DEFAULT);
    return options;
}

// The ids of the states of roadrunner, in the order of the tolerance vector of CVODE.
std::vector<std::string> state_ids(rr::RoadRunner& runner) {
    rr::ExecutableModel* model = runner.getModel();
    const int n = model->getStateVector(nullptr);
    std::vector<std::string> ids;
    for (int i = 0; i < n; ++i) {
        ids.push_back(model->getStateVectorId(static_cast<size_t>(i)));
    }
    return ids;
}

// Applies the settings of a simulation to CVODE: the absolute tolerance of every state of
// roadrunner is the one of the state of the same id in the task.
void apply_settings(rr::RoadRunner& runner, const json& settings, const std::vector<std::string>& states) {
    runner.setIntegrator("cvode");
    rr::Integrator* integrator = runner.getIntegrator();
    const std::vector<double> given = settings.at("absolute_tolerance").get<std::vector<double>>();
    if (given.size() != states.size()) {
        throw std::runtime_error("the task has " + std::to_string(given.size()) +
                                 " absolute tolerances for " + std::to_string(states.size()) + " states");
    }
    std::map<std::string, double> by_id;
    for (size_t i = 0; i < states.size(); ++i) {
        by_id[states[i]] = given[i];
    }
    std::vector<double> tolerances;
    for (const std::string& id : state_ids(runner)) {
        const auto found = by_id.find(id);
        if (found == by_id.end()) {
            throw std::runtime_error("the state '" + id + "' of roadrunner is no state of the task");
        }
        tolerances.push_back(found->second);
    }
    integrator->setValue("relative_tolerance", rr::Setting(settings.at("relative_tolerance").get<double>()));
    integrator->setValue("absolute_tolerance", rr::Setting(tolerances));
    integrator->setValue("maximum_num_steps", rr::Setting(settings.at("maximum_num_steps").get<int>()));
    integrator->setValue("maximum_time_step", rr::Setting(settings.at("maximum_time_step").get<double>()));
    integrator->setValue("initial_time_step", rr::Setting(settings.at("initial_time_step").get<double>()));
    integrator->setValue("stiff", rr::Setting(settings.at("stiff").get<bool>()));
}

json output_json(const ls::DoubleMatrix& result, const std::vector<std::string>& columns) {
    json rows = json::array();
    for (unsigned int row = 0; row < result.numRows(); ++row) {
        json values = json::array();
        for (unsigned int column = 0; column < result.numCols(); ++column) {
            values.push_back(number(result(row, column)));
        }
        rows.push_back(values);
    }
    return json{{"columns", columns}, {"values", rows}};
}

Measured measure(const json& task, const fs::path& task_path) {
    Measured measured;
    const json& config = task.at("measure");
    const size_t repetitions = config.at("repetitions").get<size_t>();
    const size_t warmups = config.at("warmups").get<size_t>();
    const size_t count = config.at("rounds").get<size_t>();
    const json& simulations = task.at("simulations");
    for (const auto& [name, simulation] : simulations.items()) {
        const std::string reason = unsupported(simulation.at("request"));
        if (!reason.empty()) {
            measured.status = {"unsupported", reason};
            return measured;
        }
    }
    const std::string sbml = read_text(task_path.parent_path() / task.at("sbml").at("file").get<std::string>());
    const std::vector<double> times = task.at("times").get<std::vector<double>>();
    const std::vector<std::string> selections = task.at("selections").get<std::vector<std::string>>();
    const std::vector<std::string> states = task.at("states").get<std::vector<std::string>>();
    const rr::LoadSBMLOptions options = load_options();

    std::optional<rr::RoadRunner> runner;
    try {
        // the first load of the model in this process, the one which compiles it
        const auto start = std::chrono::steady_clock::now();
        runner.emplace(sbml, &options);
        const std::chrono::duration<double> elapsed = std::chrono::steady_clock::now() - start;
        measured.timings["first_compile"] = timing({elapsed.count()}, 1, 0);
    } catch (const std::exception& error) {
        measured.status = {"unsupported", std::string("roadrunner cannot load the model: ") + error.what()};
        return measured;
    }
    measured.timings["load"] = timing(
        rounds(repetitions, 0, count, [&] { rr::RoadRunner other(sbml, &options); }), repetitions, 0);
    try {
        for (const auto& entry : task.at("preinit")) {
            runner->setValue("init(" + entry.at(0).get<std::string>() + ")", entry.at(1).get<double>());
        }
        runner->setSelections(selections);
        // the output of every simulation, the timed one first, before the timed calls
        std::vector<std::string> names{TIMED};
        for (const auto& [name, simulation] : simulations.items()) {
            if (name != TIMED) {
                names.push_back(name);
            }
        }
        for (const std::string& name : names) {
            apply_settings(*runner, simulations.at(name).at("settings"), states);
            runner->reset(rr::SelectionRecord::ALL);
            const ls::DoubleMatrix* result = runner->simulate(times);
            measured.outputs[name] = output_json(*result, selections);
        }
        apply_settings(*runner, simulations.at(TIMED).at("settings"), states);
        measured.timings["simulate"] = timing(rounds(repetitions, warmups, count, [&] {
                                                  runner->reset(rr::SelectionRecord::ALL);
                                                  runner->simulate(times);
                                              }),
                                              repetitions, warmups);
    } catch (const std::exception& error) {
        measured.status = {"failed", std::string("roadrunner failed: ") + error.what()};
    }
    return measured;
}

json document(const json& task, const Measured& measured) {
    json model{{"id", task.at("model").at("id")},
               {"source", task.at("model").at("source")},
               {"sha256", task.at("model").at("sha256")}};
    std::vector<std::string> tags = task.at("model").value("tags", std::vector<std::string>{});
    if (!tags.empty()) {
        std::sort(tags.begin(), tags.end());
        model["tags"] = tags;
    }
    const json& config = task.at("measure");
    return json{{"schema", "measurement/1"},
                {"created", now()},
                {"corpus", task.at("corpus")},
                {"model", model},
                {"simulation", task.at("simulation")},
                {"engine", {{"name", "roadrunner"}, {"version", engine_version()}}},
                {"path", "cpp"},
                {"status", status_json(measured.status)},
                {"timings", measured.timings},
                {"agreement", {{"core", nullptr}, {"reference", nullptr}}},
                {"values",
                 {{"repetitions", config.at("repetitions")},
                  {"warmups", config.at("warmups")},
                  {"rounds", config.at("rounds")}}},
                {"task", {{"file", task.at("file")}, {"sha256", task.at("sha256")}}},
                {"outputs", measured.outputs},
                {"environment", environment()}};
}

fs::path file_of(const json& task, const fs::path& out) {
    fs::path path = out / task.at("corpus").at("name").get<std::string>() / "roadrunner" / "cpp";
    std::vector<std::string> parts;
    std::stringstream id(task.at("model").at("id").get<std::string>());
    std::string part;
    while (std::getline(id, part, '/')) {
        if (!part.empty() && part != "." && part != "..") {
            parts.push_back(part);
        }
    }
    for (size_t i = 0; i + 1 < parts.size(); ++i) {
        path /= parts[i];
    }
    return path / ((parts.empty() ? std::string("model") : parts.back()) + ".json");
}

fs::path write(const json& measurement, const json& task, const fs::path& out) {
    const fs::path path = file_of(task, out);
    fs::create_directories(path.parent_path());
    const fs::path temporary = path.parent_path() / ("." + path.filename().string() + ".tmp");
    {
        std::ofstream stream(temporary, std::ios::binary);
        stream << measurement.dump(1) << "\n";
        if (!stream) {
            throw std::runtime_error(temporary.string() + ": cannot be written");
        }
    }
    fs::rename(temporary, path);
    return path;
}

std::vector<fs::path> task_files(const std::vector<fs::path>& arguments) {
    std::vector<fs::path> found;
    for (const fs::path& argument : arguments) {
        if (fs::is_directory(argument)) {
            std::vector<fs::path> below;
            for (const auto& entry : fs::recursive_directory_iterator(argument)) {
                if (entry.is_regular_file() && entry.path().filename() == TASK_FILE) {
                    below.push_back(entry.path());
                }
            }
            std::sort(below.begin(), below.end());
            found.insert(found.end(), below.begin(), below.end());
        } else if (fs::is_regular_file(argument)) {
            found.push_back(argument);
        } else {
            throw std::runtime_error(argument.string() + ": no task and no directory");
        }
    }
    return found;
}

}  // namespace

int main(int argc, char** argv) {
    std::optional<fs::path> out;
    std::vector<fs::path> arguments;
    for (int i = 1; i < argc; ++i) {
        const std::string argument = argv[i];
        if (argument == "--out" && i + 1 < argc) {
            out = argv[++i];
        } else if (argument == "--version") {
            std::cout << "sbmlsim-compare-cpp " << HARNESS_VERSION << " on libroadrunner "
                      << roadrunner_version() << " (" << ROADRUNNER_REVISION << " "
                      << ROADRUNNER_COMMIT << ")" << std::endl;
            return 0;
        } else if (argument == "-h" || argument == "--help") {
            std::cout << USAGE << std::endl;
            return 0;
        } else if (!argument.empty() && argument[0] == '-') {
            std::cerr << "error: unknown option " << argument << "\n" << USAGE << std::endl;
            return 2;
        } else {
            arguments.emplace_back(argument);
        }
    }
    if (!out || arguments.empty()) {
        std::cerr << "error: --out DIR and a task are required\n" << USAGE << std::endl;
        return 2;
    }
    std::vector<fs::path> files;
    try {
        files = task_files(arguments);
    } catch (const std::exception& error) {
        std::cerr << "error: " << error.what() << std::endl;
        return 1;
    }
    int code = 0;
    for (const fs::path& file : files) {
        try {
            const json task = json::parse(read_text(file));
            if (task.at("schema") != TASK_SCHEMA) {
                throw std::runtime_error(file.string() + ": the task is no " + TASK_SCHEMA);
            }
            const Measured measured = measure(task, file);
            std::cout << write(document(task, measured), task, *out).string() << std::endl;
        } catch (const std::exception& error) {
            std::cerr << "error: " << file.string() << ": " << error.what() << std::endl;
            code = 1;
        }
    }
    return code;
}
