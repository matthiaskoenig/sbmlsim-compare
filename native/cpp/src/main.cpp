// sbmlsim-compare-cpp: the C++ path of the native benchmark of sbmlsim-compare.
//
//   sbmlsim-compare-cpp --out DIR TASK...
//
// A task is a `task.json` of `python -m sbmlsim_compare native tasks`, a directory every task
// below it. The harness simulates the task as the Python path of roadrunner in sbmlsim-compare
// does (`sbmlsim_compare.simulator.executor`), with the C++ API of the same build of
// libroadrunner, so that the two paths of roadrunner measure the same simulation:
//
// - it loads the SBML that path compiles (`roadrunner.xml`, with the helper parameters of its
//   initial assignments) with LLJIT at the optimization level of the task, the one that path
//   compiled the model at (`jit_optimization`), recorded as `engine.options`;
// - it gives CVODE every setting the Python path set, read back from roadrunner (`settings`);
// - it executes the segment plan of the task (`segments`): the reset to the model as loaded
//   (the values a reset misses set back), the values before the initialization and the events
//   at the time 0 (`initialize`), a steady state, and the segments between the changes at
//   absolute times, each integrated with exact output at its times, in the local time of the
//   segment for a model whose math does not read the time, with two rows at a change after
//   the start which is an output time.
//
// The first load of the process (`first_compile`), the loads after it (`load`) and the timed
// simulation (`simulate`) are measured as the other paths do (the median of rounds, each the
// median of its timed calls), and the measurement JSON (`path: cpp`) is written into
// `DIR/<corpus>/roadrunner/cpp/<model id>.json` with the output of every simulation. A task
// the harness does not execute (a model with events, the steps of the integrator, a value
// which is a formula; the reason is `roadrunner.unsupported` of the task) is a measurement of
// the status `unsupported`.
//
// The SBML of a task must be the one it names (`roadrunner.sbml.sha256`), as the Rust path checks
// its SBML; a task whose SBML is another one cannot be read.
//
// The exit code is 0 when every task was measured, 1 for a task which cannot be read and 2 for
// a bad command line.

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <limits>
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
#include "rr/rrSelectionRecord.h"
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

// the vector extensions of a CPU a measurement records, `CPU_FEATURES` of
// `sbmlsim_compare.measurement`
const std::vector<std::string> CPU_FEATURES = {
    "sse4_2", "avx", "avx2", "fma", "avx512f", "avx512dq", "avx512bw", "avx512vl",
    "avx512_vnni", "avx512_bf16", "avx512_fp16", "amx_tile"};

// The CPU of /proc/cpuinfo: the vendor, the model name and the features of CPU_FEATURES of
// its first processor, as the Python path records it.
json cpu() {
    std::ifstream file("/proc/cpuinfo");
    std::map<std::string, std::string> fields;
    std::string line;
    while (std::getline(file, line)) {
        if (line.find_first_not_of(" \t") == std::string::npos) {
            if (!fields.empty()) break;
            continue;
        }
        const auto colon = line.find(':');
        if (colon == std::string::npos) continue;
        auto trim = [](std::string text) {
            const auto first = text.find_first_not_of(" \t");
            if (first == std::string::npos) return std::string();
            const auto last = text.find_last_not_of(" \t");
            return text.substr(first, last - first + 1);
        };
        fields.emplace(trim(line.substr(0, colon)), trim(line.substr(colon + 1)));
    }
    auto text_of = [&](const std::string& key) -> json {
        const auto found = fields.find(key);
        if (found == fields.end() || found->second.empty()) return nullptr;
        return found->second;
    };
    std::istringstream flags(fields.count("flags") ? fields["flags"] : std::string());
    std::vector<std::string> present;
    for (std::string flag; flags >> flag;) present.push_back(flag);
    json features = json::array();
    for (const auto& feature : CPU_FEATURES) {
        if (std::find(present.begin(), present.end(), feature) != present.end()) {
            features.push_back(feature);
        }
    }
    return json{{"vendor", text_of("vendor_id")}, {"model", text_of("model name")}, {"features", features}};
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
                {"libc", libc},
                {"cpu", cpu()}};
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
    // the options the model was compiled with, e.g. the optimization level of the JIT
    json options = json::object();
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

// The SHA-256 of bytes as 64 hex digits (FIPS 180-4), to check the SBML of a task as the Rust
// path and the Python readers of a task do.
std::string sha256_hex(const std::string& data) {
    static const uint32_t k[64] = {
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4,
        0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe,
        0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f,
        0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
        0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc,
        0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
        0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116,
        0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7,
        0xc67178f2};
    uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                     0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    auto rotr = [](uint32_t x, int n) { return (x >> n) | (x << (32 - n)); };
    std::string message = data;
    const uint64_t bits = static_cast<uint64_t>(data.size()) * 8;
    message.push_back(static_cast<char>(0x80));
    while (message.size() % 64 != 56) {
        message.push_back('\0');
    }
    for (int i = 7; i >= 0; --i) {
        message.push_back(static_cast<char>((bits >> (8 * i)) & 0xff));
    }
    for (size_t chunk = 0; chunk < message.size(); chunk += 64) {
        uint32_t w[64];
        for (int i = 0; i < 16; ++i) {
            w[i] = 0;
            for (int j = 0; j < 4; ++j) {
                w[i] = (w[i] << 8) | static_cast<unsigned char>(message[chunk + 4 * i + j]);
            }
        }
        for (int i = 16; i < 64; ++i) {
            const uint32_t s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
            const uint32_t s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16] + s0 + w[i - 7] + s1;
        }
        uint32_t a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
        for (int i = 0; i < 64; ++i) {
            const uint32_t t1 =
                hh + (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) + ((e & f) ^ (~e & g)) + k[i] + w[i];
            const uint32_t t2 = (rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
            hh = g;
            g = f;
            f = e;
            e = d + t1;
            d = c;
            c = b;
            b = a;
            a = t1 + t2;
        }
        h[0] += a;
        h[1] += b;
        h[2] += c;
        h[3] += d;
        h[4] += e;
        h[5] += f;
        h[6] += g;
        h[7] += hh;
    }
    std::ostringstream hex;
    for (uint32_t word : h) {
        for (int i = 3; i >= 0; --i) {
            const unsigned value = (word >> (8 * i)) & 0xff;
            hex << "0123456789abcdef"[value >> 4] << "0123456789abcdef"[value & 0xf];
        }
    }
    return hex.str();
}

// The options of the load of a model: LLJIT at the optimization level of the task, the level
// the Python path of roadrunner compiled the model at (`jit_optimization`, O0 to O3, which
// roadrunner calls NONE, LESS, DEFAULT and AGGRESSIVE).
rr::LoadSBMLOptions load_options(const std::string& level) {
    static const std::map<std::string, rr::LoadSBMLOptions::LLJIT_OPTIMIZATION_LEVELS> levels{
        {"O0", rr::LoadSBMLOptions::NONE},
        {"O1", rr::LoadSBMLOptions::LESS},
        {"O2", rr::LoadSBMLOptions::DEFAULT},
        {"O3", rr::LoadSBMLOptions::AGGRESSIVE},
    };
    const auto found = levels.find(level);
    if (found == levels.end()) {
        throw std::runtime_error("the optimization level '" + level + "' is none of O0 to O3");
    }
    rr::LoadSBMLOptions options;
    options.setLLVMBackend(rr::LoadSBMLOptions::LLJIT);
    options.setLLJitOptimizationLevel(found->second);
    return options;
}

// The machine epsilon of a double, `numpy.finfo(float).eps`.
const double EPSILON = std::numeric_limits<double>::epsilon();

// The parts of the model `reset_values` of the Python path resets (`RESET_ALL`).
const int RESET_ALL = rr::SelectionRecord::TIME | rr::SelectionRecord::RATE |
                      rr::SelectionRecord::FLOATING | rr::SelectionRecord::BOUNDARY |
                      rr::SelectionRecord::COMPARTMENT | rr::SelectionRecord::GLOBAL_PARAMETER |
                      rr::SelectionRecord::STOICHIOMETRY;

// The values of the parameters, the compartments and the amounts of the species, the last two
// only with `species` (`_state_values`, `_parameter_values` of the Python path).
std::vector<double> state_values(rr::ExecutableModel* model, bool species) {
    std::vector<double> values;
    const auto append = [&values](int n, const std::function<void(double*)>& read) {
        std::vector<double> part(static_cast<size_t>(n));
        if (n > 0) {
            read(part.data());
        }
        values.insert(values.end(), part.begin(), part.end());
    };
    append(model->getNumGlobalParameters(), [&](double* v) {
        model->getGlobalParameterValues(static_cast<size_t>(model->getNumGlobalParameters()), nullptr, v);
    });
    append(model->getNumCompartments(), [&](double* v) {
        model->getCompartmentVolumes(static_cast<size_t>(model->getNumCompartments()), nullptr, v);
    });
    if (species) {
        append(model->getNumBoundarySpecies(), [&](double* v) {
            model->getBoundarySpeciesAmounts(static_cast<size_t>(model->getNumBoundarySpecies()), nullptr, v);
        });
        append(model->getNumFloatingSpecies(), [&](double* v) {
            model->getFloatingSpeciesAmounts(static_cast<size_t>(model->getNumFloatingSpecies()), nullptr, v);
        });
    }
    return values;
}

// The model as loaded, which every initialization restores (`_loaded_state`).
struct LoadedState {
    std::vector<std::string> ids;
    std::vector<double> values;
    std::vector<bool> settable;
};

LoadedState loaded_state(rr::RoadRunner& runner) {
    rr::ExecutableModel* model = runner.getModel();
    LoadedState state;
    for (int i = 0; i < model->getNumGlobalParameters(); ++i) {
        state.ids.push_back(model->getGlobalParameterId(static_cast<size_t>(i)));
    }
    for (int i = 0; i < model->getNumCompartments(); ++i) {
        state.ids.push_back(model->getCompartmentId(static_cast<size_t>(i)));
    }
    for (int i = 0; i < model->getNumBoundarySpecies(); ++i) {
        state.ids.push_back(model->getBoundarySpeciesId(static_cast<size_t>(i)));
    }
    for (int i = 0; i < model->getNumFloatingSpecies(); ++i) {
        state.ids.push_back(model->getFloatingSpeciesId(static_cast<size_t>(i)));
    }
    state.values = state_values(model, true);
    const std::vector<std::string> rules = runner.getAssignmentRuleIds();
    for (const std::string& id : state.ids) {
        state.settable.push_back(std::find(rules.begin(), rules.end(), id) == rules.end());
    }
    return state;
}

// The executor of the Python path of roadrunner (`sbmlsim_compare.simulator.executor`) for the
// segment plan of a task: a model without events and an output of times.
class Executor {
  public:
    Executor(rr::RoadRunner& runner, const json& segments, std::vector<std::string> selections)
        : runner_(runner), plan_(segments), selections_(std::move(selections)), state_(loaded_state(runner)) {
        runner_.setSelections(selections_);
    }

    // Applies the settings of CVODE of a simulation as the Python path set them.
    void settings(const json& values) {
        rr::Integrator* integrator = runner_.getIntegrator();
        for (const auto& [key, value] : values.items()) {
            if (key == "relative_tolerance" || key == "absolute_tolerance") {
                continue;
            }
            integrator->setValue(key, setting(value));
        }
        integrator->setValue("relative_tolerance", setting(values.at("relative_tolerance")));
        integrator->setValue("absolute_tolerance", setting(values.at("absolute_tolerance")));
    }

    // One simulation: the initialization and the segments, the output a row per output time.
    std::vector<std::vector<double>> run() {
        initialize();
        if (!plan_.at("steady_state").is_null()) {
            steady_state(plan_.at("steady_state"));
        }
        std::vector<std::vector<double>> rows = segments();
        reset_pending_ = false;
        const double shift = plan_.at("time_shift").get<double>();
        for (auto& row : rows) {
            row[0] += shift;
            for (size_t k = 1; k < selections_.size(); ++k) {
                if (selections_[k] == "time") {
                    row[k] = row[0];
                }
            }
        }
        return rows;
    }

  private:
    static rr::Setting setting(const json& value) {
        if (value.is_boolean()) {
            return rr::Setting(value.get<bool>());
        }
        if (value.is_number_integer()) {
            return rr::Setting(value.get<int>());
        }
        if (value.is_number()) {
            return rr::Setting(value.get<double>());
        }
        if (value.is_string()) {
            return rr::Setting(value.get<std::string>());
        }
        return rr::Setting(value.get<std::vector<double>>());
    }

    // Sets back every value which differs from the model as loaded (`_restore_loaded_state`).
    void restore(bool species) {
        const std::vector<double> current = state_values(runner_.getModel(), species);
        for (size_t k = 0; k < current.size(); ++k) {
            const double loaded = state_.values[k];
            const bool both_nan = std::isnan(loaded) && std::isnan(current[k]);
            if (current[k] != loaded && state_.settable[k] && !both_nan) {
                runner_.setValue(state_.ids[k], loaded);
            }
        }
    }

    // `RoadrunnerSBMLModel.initialize`: the reset of the model after a simulation, the values
    // as loaded, the values before the initialization and the events at the time 0.
    void initialize() {
        rr::Integrator* integrator = runner_.getIntegrator();
        rr::ExecutableModel* model = runner_.getModel();
        if (!reset_pending_) {
            restore(false);
            integrator->setIntegrationStartTime(0.0);
            model->setIntegrationStartTime(0.0);
            model->reset(RESET_ALL);
            reset_pending_ = true;
        }
        restore(true);
        for (const auto& action : plan_.at("initialize")) {
            apply(action);
        }
        integrator->setIntegrationStartTime(0.0);
        model->setIntegrationStartTime(0.0);
        model->setTime(-std::numeric_limits<double>::infinity());
        integrator->restart(0.0);
    }

    // One action of an initialization or a change: a value, else the value of a helper, set
    // on its target; a compartment keeps the concentrations of the species it names.
    void apply(const json& action) {
        const double value = action.contains("value") ? action.at("value").get<double>()
                                                      : runner_.getValue(action.at("from").get<std::string>());
        if (action.contains("compartment")) {
            std::vector<std::pair<std::string, double>> kept;
            for (const auto& species : action.at("keep")) {
                const std::string selection = "[" + species.get<std::string>() + "]";
                kept.emplace_back(selection, runner_.getValue(selection));
            }
            runner_.setValue(action.at("compartment").get<std::string>(), value);
            for (const auto& [selection, concentration] : kept) {
                runner_.setValue(selection, concentration);
            }
        } else {
            runner_.setValue(action.at("set").get<std::string>(), value);
        }
    }

    // `_simulate_times`: exact output at the times of a grid, the first the start.
    std::vector<std::vector<double>> simulate_times(const std::vector<double>& grid) {
        rr::Integrator* integrator = runner_.getIntegrator();
        integrator->setValue("variable_step_size", rr::Setting(false));
        rr::SimulateOptions& options = runner_.getSimulateOptions();
        options.reset();
        options.setTimes(grid);
        options.output_file = "";
        const ls::DoubleMatrix* result = runner_.simulate(&options);
        std::vector<std::vector<double>> rows;
        for (unsigned int row = 0; row < result->numRows(); ++row) {
            std::vector<double> values;
            for (unsigned int column = 0; column < result->numCols(); ++column) {
                values.push_back((*result)(row, column));
            }
            rows.push_back(values);
        }
        return rows;
    }

    // `executor.steady_state`: horizons growing by ten until the rates of change vanish.
    void steady_state(const json& plan) {
        const double atol = plan.at("absolute_tolerance").get<double>();
        const double rtol = plan.at("relative_tolerance").get<double>();
        const double max_time = plan.at("max_time").get<double>();
        const std::vector<std::string> states = plan.at("states").get<std::vector<std::string>>();
        const double start = 0.0;
        double time = start;
        double horizon = 1.0;
        while (true) {
            const double end = start + std::min(horizon, max_time);
            simulate_times({time, end});
            time = end;
            const std::vector<double> rates = runner_.getRatesOfChange();
            bool steady = true;
            for (size_t k = 0; k < rates.size(); ++k) {
                const double state = k < states.size() ? std::abs(runner_.getValue(states[k])) : 0.0;
                if (!(std::abs(rates[k]) <= atol + rtol * state)) {
                    steady = false;
                }
            }
            if (steady) {
                return;
            }
            if (time - start >= max_time) {
                throw std::runtime_error("the model did not reach a steady state up to the time " +
                                         std::to_string(max_time));
            }
            horizon *= 10.0;
        }
    }

    // `integrable` of the Python path: whether CVODE integrates from the start to the stop.
    static bool integrable(double start, double stop) {
        const double distance = stop - start;
        return distance > 0.0 && distance >= 2.0 * (EPSILON * std::max(std::abs(start), std::abs(stop)));
    }

    // The current values of the selections, the time first (`_state`, `_held`).
    std::vector<double> current(double time) {
        std::vector<double> row{time};
        for (size_t k = 1; k < selections_.size(); ++k) {
            row.push_back(runner_.getValue(selections_[k]));
        }
        return row;
    }

    // `_simulate` of the Python path for a model without events and an output of times.
    std::vector<std::vector<double>> segments() {
        const double start = plan_.at("start").get<double>();
        const double end = plan_.at("end").get<double>();
        const bool local = plan_.at("local_time").get<bool>();
        const std::vector<double> times = plan_.at("times").get<std::vector<double>>();
        std::map<double, const json*> changes;
        for (const auto& change : plan_.at("changes")) {
            changes[change.at("time").get<double>()] = &change.at("actions");
        }
        std::vector<double> points{start, end};
        for (const auto& [time, actions] : changes) {
            points.push_back(time);
        }
        std::sort(points.begin(), points.end());
        points.erase(std::unique(points.begin(), points.end()), points.end());
        const auto is_time = [&times](double t) { return std::find(times.begin(), times.end(), t) != times.end(); };

        std::vector<std::vector<std::vector<double>>> blocks;
        for (size_t k = 0; k + 1 < points.size(); ++k) {
            const double a = points[k], b = points[k + 1];
            const bool before_change = changes.count(b) > 0;
            if (changes.count(a) > 0) {
                for (const auto& action : *changes.at(a)) {
                    apply(action);
                }
            }
            const double offset = local ? a : 0.0;
            const double s = a - offset, stop = b - offset;
            std::vector<double> wanted;
            for (double t : times) {
                if (t >= a && (before_change ? t < b : t <= b)) {
                    wanted.push_back(t);
                }
            }
            std::vector<std::vector<double>> block;
            if (!integrable(s, stop)) {
                if (before_change && is_time(b)) {
                    wanted.push_back(b);
                }
                for (double t : wanted) {
                    block.push_back(current(t));
                }
            } else {
                std::vector<double> shifted;
                for (double t : wanted) {
                    shifted.push_back(std::min(t - offset, stop));
                }
                // `_output_grid`: the sorted, distinct start, output times and stop
                std::vector<double> all{s};
                all.insert(all.end(), shifted.begin(), shifted.end());
                all.push_back(stop);
                std::sort(all.begin(), all.end());
                std::vector<double> grid;
                for (double t : all) {
                    if (grid.empty() || grid.back() != t) {
                        grid.push_back(t);
                    }
                }
                std::vector<bool> asked(grid.size(), false);
                for (double t : shifted) {
                    asked[static_cast<size_t>(std::lower_bound(grid.begin(), grid.end(), t) - grid.begin())] = true;
                }
                const std::vector<std::vector<double>> result = simulate_times(grid);
                size_t next = 0;
                for (size_t i = 0; i < grid.size() && i < result.size(); ++i) {
                    if (asked[i]) {
                        block.push_back(result[i]);
                    }
                }
                if (block.size() != wanted.size()) {
                    throw std::runtime_error("the output times of a segment are not distinct in local time");
                }
                for (std::vector<double>& row : block) {
                    row[0] = wanted[next++];
                }
                if (before_change && is_time(b)) {
                    std::vector<double> state = result.back();
                    state[0] = b;
                    block.push_back(state);
                }
            }
            blocks.push_back(block);
        }
        const bool at_end = !blocks.empty() && !blocks.back().empty() && blocks.back().back()[0] == end;
        if (changes.count(end) > 0) {
            for (const auto& action : *changes.at(end)) {
                apply(action);
            }
            if (at_end) {
                if (end > start) {
                    blocks.back().push_back(current(end));
                } else {
                    blocks.back().back() = current(end);
                }
            }
        }
        std::vector<std::vector<double>> rows;
        for (const auto& block : blocks) {
            rows.insert(rows.end(), block.begin(), block.end());
        }
        return rows;
    }

    rr::RoadRunner& runner_;
    const json& plan_;
    std::vector<std::string> selections_;
    LoadedState state_;
    bool reset_pending_ = true;
};

json output_json(const std::vector<std::vector<double>>& rows, const std::vector<std::string>& columns) {
    json values = json::array();
    for (const auto& row : rows) {
        json line = json::array();
        for (double value : row) {
            line.push_back(number(value));
        }
        values.push_back(line);
    }
    return json{{"columns", columns}, {"values", values}};
}

Measured measure(const json& task, const fs::path& task_path) {
    Measured measured;
    const json& config = task.at("measure");
    const size_t repetitions = config.at("repetitions").get<size_t>();
    const size_t warmups = config.at("warmups").get<size_t>();
    const size_t count = config.at("rounds").get<size_t>();
    const json& roadrunner = task.at("roadrunner");
    if (!roadrunner.at("unsupported").is_null()) {
        measured.status = {"unsupported", roadrunner.at("unsupported").get<std::string>()};
        return measured;
    }
    const fs::path sbml_path =
        task_path.parent_path() / roadrunner.at("sbml").at("file").get<std::string>();
    const std::string sbml = read_text(sbml_path);
    // the SBML must be the one the task names, as the Rust path checks its SBML
    const std::string digest = sha256_hex(sbml);
    if (digest != roadrunner.at("sbml").at("sha256").get<std::string>()) {
        throw std::runtime_error(sbml_path.string() + ": the sha256 of the SBML is " + digest +
                                 ", the task names " +
                                 roadrunner.at("sbml").at("sha256").get<std::string>());
    }
    const std::vector<std::string> selections = roadrunner.at("selections").get<std::vector<std::string>>();
    const json& simulations = roadrunner.at("simulations");
    const std::string level = roadrunner.at("jit_optimization").get<std::string>();
    const rr::LoadSBMLOptions options = load_options(level);
    measured.options["jit_optimization"] = level;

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
        Executor executor(*runner, roadrunner.at("segments"), selections);
        // the output of every simulation, the timed one first, before the timed calls
        std::vector<std::string> names{TIMED};
        for (const auto& [name, simulation] : simulations.items()) {
            if (name != TIMED) {
                names.push_back(name);
            }
        }
        for (const std::string& name : names) {
            executor.settings(simulations.at(name).at("settings"));
            measured.outputs[name] = output_json(executor.run(), selections);
        }
        executor.settings(simulations.at(TIMED).at("settings"));
        measured.timings["simulate"] =
            timing(rounds(repetitions, warmups, count, [&] { executor.run(); }), repetitions, warmups);
    } catch (const std::exception& error) {
        measured.status = {"failed", std::string("roadrunner failed: ") + error.what()};
    }
    return measured;
}

json engine_json(const Measured& measured) {
    json engine{{"name", "roadrunner"}, {"version", engine_version()}};
    if (!measured.options.empty()) {
        engine["options"] = measured.options;
    }
    return engine;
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
                {"engine", engine_json(measured)},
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
