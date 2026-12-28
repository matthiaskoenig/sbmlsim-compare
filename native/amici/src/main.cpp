// sbmlsim-compare-amici: the C++ path of AMICI of the native benchmark of sbmlsim-compare.
//
//   sbmlsim-compare-amici REPLAY RESULT
//
// REPLAY is the replay `python -m sbmlsim_compare native python` writes for a task beside it
// (`amici.replay`, `sbmlsim_compare.native.amici_path`): every call the Python path of AMICI
// made into AMICI in one timed simulation of the task, in its order, with every number it set:
//
// - `simulate`: the relative and the absolute tolerance, the most steps and the largest step of
//   the Python path on the one solver of the model, the free parameters, the start time, the
//   initial state and the output times of the model, then `run_simulation`, as
//   `AmiciSBMLModel.prepare` and the executor of AMICI do (AMICI 1.3 sets the root finding back
//   at the start of every simulation, so a solver serves them all);
// - `initial_state`: the free parameters, the start time 0 and no initial state of its own,
//   then `get_initial_state`, which evaluates the initial assignments, as
//   `AmiciSBMLModel._start` does.
//
// The harness is compiled against the static library of the model the extension of the Python
// path links and the library of AMICI of the installed package (CMakeLists.txt), so the two paths
// run the same object code. It measures the creation of the model (`load`, the generated
// `get_model`) and the replay of every call of the timed simulation (`simulate`) as the other
// paths do: the median of rounds, each the median of its timed calls. RESULT gets the time of
// every round and the output of every call, the time, the states and the expressions of every
// row, every number as a hexadecimal float, so the Python path compares them bit for bit and
// writes the measurement.
//
// The exit code is 0 when the replay ran, 1 for a replay which cannot be read or a call AMICI
// failed and 2 for a bad command line.

#include <algorithm>
#include <chrono>
#include <cinttypes>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <functional>
#include <iostream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include <amici/amici.h>

// `amici::generic_model::get_model` of the model: AMICI 1.3.0 declares it in the
// `wrapfunctions.h` it writes into the directory of a model, the releases after it in a header
// of the library, and write no `wrapfunctions.h`
#if __has_include(<amici/generic_model.h>)
#include <amici/generic_model.h>
#else
#include "wrapfunctions.h"
#endif

namespace {

const char* const USAGE = "usage: sbmlsim-compare-amici REPLAY RESULT";
const char* const REPLAY_SCHEMA = "amicireplay/2";
const char* const RESULT_SCHEMA = "amicireplay-result/2";

// A call of the Python path into AMICI.
struct Call {
    std::string kind;
    double t0 = 0.0;
    std::vector<double> parameters;
    std::vector<double> initial_state;
    std::vector<double> timepoints;
    double relative_tolerance = 0.0;
    double absolute_tolerance = 0.0;
    long max_steps = 0;
    double max_step_size = 0.0;
};

// What a call gave: its status and its rows, the time, the states and then the expressions of
// each.
struct Output {
    int status = 0;
    size_t rows = 0;
    size_t states = 0;
    size_t expressions = 0;
    std::vector<double> values;
};

// The calls of one simulation of the replay: the timed one, which the harness measures, and
// the one of the agreement with the engine core, which it replays once.
struct Phase {
    std::string name;
    std::vector<Call> calls;
};

struct Replay {
    size_t repetitions = 0;
    size_t warmups = 0;
    size_t rounds = 0;
    std::vector<Phase> phases;
};

double hex(const std::string& text) {
    char* end = nullptr;
    const double value = std::strtod(text.c_str(), &end);
    if (end == text.c_str() || *end != '\0') {
        throw std::runtime_error("not a number: " + text);
    }
    return value;
}

std::vector<double> numbers(std::istringstream& line, const std::string& name) {
    std::string word;
    size_t count = 0;
    if (!(line >> word) || word != name || !(line >> count)) {
        throw std::runtime_error("expected '" + name + " <count> ...'");
    }
    std::vector<double> values(count);
    for (size_t k = 0; k < count; ++k) {
        if (!(line >> word)) {
            throw std::runtime_error("too few values of '" + name + "'");
        }
        values[k] = hex(word);
    }
    return values;
}

std::istringstream next_line(std::istream& in) {
    std::string line;
    if (!std::getline(in, line)) {
        throw std::runtime_error("the replay ends early");
    }
    return std::istringstream(line);
}

Replay read_replay(const std::string& path) {
    std::ifstream in(path);
    if (!in) {
        throw std::runtime_error("cannot read " + path);
    }
    std::string schema;
    std::getline(in, schema);
    if (schema != REPLAY_SCHEMA) {
        throw std::runtime_error("the replay is '" + schema + "', not " + REPLAY_SCHEMA);
    }
    Replay replay;
    std::string word;
    auto measure = next_line(in);
    if (!(measure >> word) || word != "measure" ||
        !(measure >> replay.repetitions >> replay.warmups >> replay.rounds)) {
        throw std::runtime_error("expected 'measure <repetitions> <warmups> <rounds>'");
    }
    // a block of calls per simulation, `phase <name> <count>`
    std::string line;
    while (std::getline(in, line)) {
        std::istringstream header(line);
        size_t count = 0;
        Phase phase;
        if (!(header >> word) || word != "phase" || !(header >> phase.name >> count)) {
            break;  // the notes, which the harness ignores
        }
        for (size_t k = 0; k < count; ++k) {
        Call call;
        auto kind = next_line(in);
        kind >> call.kind;
        if (call.kind == "simulate") {
            auto t0 = next_line(in);
            if (!(t0 >> word) || word != "t0" || !(t0 >> word)) {
                throw std::runtime_error("expected 't0 <time>'");
            }
            call.t0 = hex(word);
            auto p = next_line(in);
            call.parameters = numbers(p, "p");
            auto x0 = next_line(in);
            call.initial_state = numbers(x0, "x0");
            auto ts = next_line(in);
            call.timepoints = numbers(ts, "ts");
            auto solver = next_line(in);
            std::string rtol, atol, steps, step;
            if (!(solver >> word >> rtol >> atol >> steps >> step) || word != "solver") {
                throw std::runtime_error("expected 'solver <rtol> <atol> <steps> <step>'");
            }
            call.relative_tolerance = hex(rtol);
            call.absolute_tolerance = hex(atol);
            call.max_steps = std::stol(steps);
            call.max_step_size = hex(step);
        } else if (call.kind == "initial_state") {
            auto p = next_line(in);
            call.parameters = numbers(p, "p");
        } else {
            throw std::runtime_error("unknown call '" + call.kind + "'");
        }
        phase.calls.push_back(std::move(call));
        }
        replay.phases.push_back(std::move(phase));
    }
    if (replay.phases.empty()) {
        throw std::runtime_error("expected 'phase <name> <count>'");
    }
    return replay;
}

// Make one call into AMICI as the Python path made it, with the solver of the model; its output
// when `output` is given.
void make(amici::Model& model, amici::Solver& solver, const Call& call, Output* output) {
    if (call.kind == "initial_state") {
        model.set_free_parameters(call.parameters);
        model.set_t0(0.0);
        model.set_initial_state(std::vector<amici::realtype>{});
        const auto x0 = model.get_initial_state();
        if (output != nullptr) {
            output->rows = 1;
            output->states = x0.size();
            output->values.push_back(0.0);
            output->values.insert(output->values.end(), x0.begin(), x0.end());
        }
        return;
    }
    solver.set_relative_tolerance(call.relative_tolerance);
    solver.set_absolute_tolerance(call.absolute_tolerance);
    solver.set_max_steps(call.max_steps);
    solver.set_max_step_size(call.max_step_size);
    model.set_free_parameters(call.parameters);
    model.set_t0(call.t0);
    model.set_initial_state(call.initial_state);
    model.set_timepoints(call.timepoints);
    const auto rdata = amici::run_simulation(solver, nullptr, model);
    if (output != nullptr) {
        output->status = rdata->status;
        output->rows = static_cast<size_t>(rdata->nt);
        output->states = static_cast<size_t>(rdata->nx_rdata);
        output->expressions = static_cast<size_t>(rdata->nw);
        for (size_t row = 0; row < output->rows; ++row) {
            output->values.push_back(rdata->ts[row]);
            for (size_t k = 0; k < output->states; ++k) {
                output->values.push_back(rdata->x[row * output->states + k]);
            }
            for (size_t k = 0; k < output->expressions; ++k) {
                output->values.push_back(rdata->w[row * output->expressions + k]);
            }
        }
    }
    if (rdata->status != 0) {
        throw std::runtime_error("AMICI failed a call of the replay, status " +
                                 std::to_string(rdata->status));
    }
}

double median(std::vector<double> values) {
    std::sort(values.begin(), values.end());
    const size_t n = values.size();
    return n % 2 == 1 ? values[n / 2] : (values[n / 2 - 1] + values[n / 2]) / 2.0;
}

// The time of every round of a function: `warmups` untimed calls, then the median of
// `repetitions` timed calls, `rounds` times, the method of every path.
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

std::string hexadecimal(double value) {
    char buffer[64];
    std::snprintf(buffer, sizeof buffer, "%a", value);
    return buffer;
}

void write_rounds(std::ostream& out, const std::string& name, const std::vector<double>& values) {
    out << name;
    for (const double value : values) {
        out << ' ' << hexadecimal(value);
    }
    out << '\n';
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 3) {
        std::cerr << USAGE << '\n';
        return 2;
    }
    try {
        const Replay replay = read_replay(argv[1]);
        // the outputs of one replay of every simulation, before the timed ones
        auto model = amici::generic_model::get_model();
        // no parameter of a sensitivity, as `AmiciSBMLModel` sets it: AMICI keeps a state of the
        // sensitivities of every parameter of the list at every output time whether or not it
        // computes them, the states times the parameters per output time
        model->set_parameter_list(std::vector<int>{});
        // the solver of the model, which `AmiciSBMLModel` creates with it
        auto solver = model->create_solver();
        std::vector<std::vector<Output> > outputs(replay.phases.size());
        for (size_t p = 0; p < replay.phases.size(); ++p) {
            const std::vector<Call>& calls = replay.phases[p].calls;
            outputs[p].resize(calls.size());
            for (size_t k = 0; k < calls.size(); ++k) {
                make(*model, *solver, calls[k], &outputs[p][k]);
            }
        }
        // the first phase is the timed simulation, which the rounds measure
        const std::vector<Call>& timed = replay.phases.at(0).calls;
        const auto load = rounds(replay.repetitions, 0, replay.rounds, [] {
            auto created = amici::generic_model::get_model();
            created->set_parameter_list(std::vector<int>{});
            auto created_solver = created->create_solver();
        });
        const auto simulate =
            rounds(replay.repetitions, replay.warmups, replay.rounds, [&model, &solver, &timed] {
                for (const Call& call : timed) {
                    make(*model, *solver, call, nullptr);
                }
            });
        std::ofstream out(argv[2]);
        out << RESULT_SCHEMA << '\n' << "harness " << HARNESS_VERSION << '\n';
        write_rounds(out, "load", load);
        write_rounds(out, "simulate", simulate);
        for (size_t p = 0; p < replay.phases.size(); ++p) {
            out << "phase " << replay.phases[p].name << ' ' << outputs[p].size() << '\n';
            for (size_t k = 0; k < outputs[p].size(); ++k) {
                const Output& output = outputs[p][k];
                out << "call " << replay.phases[p].calls[k].kind << ' ' << output.status << ' '
                    << output.rows << ' ' << output.states << ' ' << output.expressions << '\n';
                const size_t width = 1 + output.states + output.expressions;
                for (size_t row = 0; row < output.rows; ++row) {
                    for (size_t k2 = 0; k2 < width; ++k2) {
                        out << (k2 == 0 ? "" : " ")
                            << hexadecimal(output.values[row * width + k2]);
                    }
                    out << '\n';
                }
            }
        }
        if (!out) {
            throw std::runtime_error(std::string("cannot write ") + argv[2]);
        }
    } catch (const std::exception& err) {
        std::cerr << "sbmlsim-compare-amici: " << err.what() << '\n';
        return 1;
    }
    return 0;
}
