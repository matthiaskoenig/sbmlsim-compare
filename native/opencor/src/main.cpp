// sbmlsim-compare-opencor: the C++ path of OpenCOR of the native benchmark of sbmlsim-compare.
//
//   sbmlsim-compare-opencor TIMED_REPLAY AGREEMENT_REPLAY RESULT
//
// REPLAY is the replay `python -m sbmlsim_compare native python` writes for a task beside it
// (`opencor.replay`, `sbmlsim_compare.native.opencor_path`): every run of libOpenCOR the Python
// path of OpenCOR made in one timed simulation of the task, in its order, with the document it
// ran (the CellML sbml2cellml converted, `<replay>.<k>.cellml` beside the replay, the first the
// model as loaded), its changes as the text libOpenCOR read, its times and the settings of
// CVODE, as `sbmlsim_compare.model.model_opencor.run_document` runs it.
//
// The harness is compiled against the C++ library of the release of libOpenCOR the Python path
// runs (CMakeLists.txt). It measures the load of the CellML of the model into a document and its
// instantiation, which compiles the model (`instantiate`, as `model_opencor.load_document`), and
// the replay of every run of the timed simulation on the documents it loaded before
// (`simulate`), as the other paths do: the median of rounds, each the median of its timed calls.
// RESULT gets the version of the library, the time of every round and every
// requested SBML selection in the output rows, in hexadecimal floating point, so the Python path
// compares them bit for bit and writes the measurement.
//
// The exit code is 0 when the replay ran, 1 for a replay which cannot be read or a run libOpenCOR
// failed and 2 for a bad command line.

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unistd.h>
#include <utility>
#include <vector>

#include <libopencor>

namespace {

const char* const USAGE = "usage: sbmlsim-compare-opencor TIMED_REPLAY AGREEMENT_REPLAY RESULT";
const char* const REPLAY_SCHEMA = "opencorreplay/2";
const char* const RESULT_SCHEMA = "opencorreplay-result/2";
// the component of the CellML model sbml2cellml writes (`model_opencor.COMPONENT`)
const char* const COMPONENT = "sbml";
// the directory of the names libOpenCOR reads a model from memory under
// (`model_opencor.MODEL_DIRECTORY`), a path which does not exist
const char* const MODEL_DIRECTORY = "/sbmlsim-compare-opencor";

struct Selection {
    std::string op;
    size_t value, compartment;
};

struct Row {
    size_t source, destination;
    double time;
};

// A run of libOpenCOR of the Python path.
struct Call {
    std::vector<Row> rows;
    size_t document = 0;
    double start = 0.0;
    double end = 0.0;
    int steps = 0;
    bool steady = false;
    double relative_tolerance = 0.0;
    double absolute_tolerance = 0.0;
    int maximum_number_of_steps = 0;
    double maximum_step = 0.0;
    std::vector<std::pair<std::string, std::string>> changes;
};

struct Replay {
    std::string task;
    size_t repetitions = 0;
    size_t warmups = 0;
    size_t rounds = 0;
    std::vector<std::string> documents;
    std::vector<Call> calls;
    std::vector<Selection> selections;
    size_t rows = 0;
};

std::string next_line(std::istream& in, const char* what) {
    std::string line;
    if (!std::getline(in, line)) {
        throw std::runtime_error(std::string("the replay ends before ") + what);
    }
    return line;
}

double hex_double(const std::string& text) {
    size_t used = 0;
    const double value = std::stod(text, &used);
    if (used != text.size()) {
        throw std::runtime_error("not a number: " + text);
    }
    return value;
}

std::string read_file(const std::filesystem::path& path) {
    std::ifstream in(path, std::ios::binary);
    if (!in) {
        throw std::runtime_error("cannot read " + path.string());
    }
    std::stringstream text;
    text << in.rdbuf();
    return text.str();
}

Replay read_replay(const std::filesystem::path& path, const std::string& phase) {
    std::ifstream in(path);
    if (!in) {
        throw std::runtime_error("cannot read the replay " + path.string());
    }
    if (next_line(in, "its schema") != REPLAY_SCHEMA) {
        throw std::runtime_error(std::string("the replay is no ") + REPLAY_SCHEMA);
    }
    Replay replay;
    std::string word;
    std::istringstream measure(next_line(in, "measure"));
    if (!(measure >> word) || word != "measure" ||
        !(measure >> replay.repetitions >> replay.warmups >> replay.rounds)) {
        throw std::runtime_error("expected 'measure <repetitions> <warmups> <rounds>'");
    }
    size_t count = 0;
    std::istringstream documents(next_line(in, "documents"));
    if (!(documents >> word >> count) || word != "documents") {
        throw std::runtime_error("expected 'documents <count>'");
    }
    for (size_t k = 0; k < count; ++k) {
        std::istringstream document(next_line(in, "a document"));
        size_t index = 0;
        std::string file;
        if (!(document >> word >> index >> file) || word != "document" || index != k) {
            throw std::runtime_error("expected 'document <k> <file>'");
        }
        replay.documents.push_back(read_file(path.parent_path() / file));
    }
    std::istringstream calls(next_line(in, "calls"));
    if (!(calls >> word >> count) || word != "calls") {
        throw std::runtime_error("expected 'calls <count>'");
    }
    for (size_t k = 0; k < count; ++k) {
        Call call;
        std::string start, end, rtol, atol, step;
        int steady = 0;
        std::istringstream run(next_line(in, "a run"));
        if (!(run >> word >> call.document >> start >> end >> call.steps >> steady) ||
            word != "run" || call.document >= replay.documents.size()) {
            throw std::runtime_error("expected 'run <document> <start> <end> <steps> <steady>'");
        }
        call.start = hex_double(start);
        call.end = hex_double(end);
        call.steady = steady != 0;
        std::istringstream solver(next_line(in, "the solver"));
        if (!(solver >> word >> rtol >> atol >> call.maximum_number_of_steps >> step) ||
            word != "solver") {
            throw std::runtime_error("expected 'solver <rtol> <atol> <steps> <step>'");
        }
        call.relative_tolerance = hex_double(rtol);
        call.absolute_tolerance = hex_double(atol);
        call.maximum_step = hex_double(step);
        size_t changes = 0;
        std::istringstream header(next_line(in, "the changes"));
        if (!(header >> word >> changes) || word != "changes") {
            throw std::runtime_error("expected 'changes <count>'");
        }
        for (size_t c = 0; c < changes; ++c) {
            std::istringstream change(next_line(in, "a change"));
            std::string name, value;
            if (!(change >> name >> value)) {
                throw std::runtime_error("expected '<variable> <value>'");
            }
            call.changes.emplace_back(name, value);
        }
        replay.calls.push_back(std::move(call));
    }
    std::istringstream selections(next_line(in, "selections"));
    if (!(selections >> word >> count) || word != "selections" || count == 0) {
        throw std::runtime_error("expected a non-empty selection list");
    }
    for (size_t k = 0; k < count; ++k) {
        Selection selection;
        std::istringstream line(next_line(in, "a selection"));
        if (!(line >> selection.op >> selection.value >> selection.compartment) ||
            (selection.op != "time" && selection.op != "=" && selection.op != "*" && selection.op != "/")) {
            throw std::runtime_error("invalid selection");
        }
        replay.selections.push_back(selection);
    }
    std::istringstream rows(next_line(in, "rows"));
    if (!(rows >> word >> replay.rows) || word != "rows") {
        throw std::runtime_error("expected output rows");
    }
    for (size_t k = 0; k < replay.rows; ++k) {
        size_t call, source;
        std::string time;
        std::istringstream line(next_line(in, "an output row"));
        if (!(line >> call >> source >> time) || call >= replay.calls.size() ||
            source > static_cast<size_t>(replay.calls[call].steps)) {
            throw std::runtime_error("invalid output row");
        }
        replay.calls[call].rows.push_back({source, k, hex_double(time)});
    }
    if (next_line(in, "phase") != "phase " + phase) {
        throw std::runtime_error("expected the " + phase + " replay");
    }
    std::istringstream task(next_line(in, "task"));
    if (!(task >> word >> replay.task) || word != "task") {
        throw std::runtime_error("missing replay task hash");
    }
    return replay;
}

void raise_issues(const std::string& what, const libOpenCOR::IssuePtrs& issues) {
    if (!issues.empty()) {
        std::string message = what + ":";
        for (const auto& issue : issues) {
            message += " " + issue->description();
        }
        throw std::runtime_error(message);
    }
}

// The load of a CellML document into a SED-ML document and its instantiation, which compiles the
// model, as `model_opencor.load_document`: a file of a name of its own, which the file manager
// does not keep.
libOpenCOR::SedDocumentPtr load_document(const std::string& cellml) {
    static size_t loaded = 0;
    const auto name = std::string(MODEL_DIRECTORY) + "/" + std::to_string(getpid()) + "-cpp-" +
                      std::to_string(loaded++) + ".cellml";
    auto file = libOpenCOR::File::create(name);
    file->setContents(libOpenCOR::UnsignedChars(cellml.begin(), cellml.end()));
    raise_issues("file", file->issues());
    auto document = libOpenCOR::SedDocument::create(file);
    raise_issues("document", document->issues());
    libOpenCOR::FileManager::instance().unmanage(file);
    auto instance = document->instantiate();
    raise_issues("instance", instance->issues());
    return document;
}

// The values of every variable of every row of a run, row by row, as `model_opencor.run_document`
// gives them: the variable of integration, the states, the algebraic variables, the constants and
// the computed constants; a constant is its value repeated per row, a steady state one row
// repeated for every output time.
struct Values {
    size_t rows = 0;
    size_t columns = 0;
    std::vector<double> data;
};

void run_document(const libOpenCOR::SedDocumentPtr& document, const Call& call,
                  const std::vector<Selection>& selections, Values& output) {
    const auto& model = document->models()[0];
    model->removeAllChanges();
    for (const auto& [name, value] : call.changes) {
        model->addChange(libOpenCOR::SedChangeAttribute::create(COMPONENT, name, value));
    }
    if (!call.steady) {
        auto simulation =
            std::dynamic_pointer_cast<libOpenCOR::SedUniformTimeCourse>(document->simulations()[0]);
        simulation->setInitialTime(call.start);
        simulation->setOutputStartTime(call.start);
        simulation->setOutputEndTime(call.end);
        simulation->setNumberOfSteps(call.steps);
        auto solver = std::dynamic_pointer_cast<libOpenCOR::SolverCvode>(simulation->odeSolver());
        solver->setRelativeTolerance(call.relative_tolerance);
        solver->setAbsoluteTolerance(call.absolute_tolerance);
        solver->setMaximumNumberOfSteps(call.maximum_number_of_steps);
        solver->setMaximumStep(call.maximum_step);
    }
    auto instance = document->instantiate();
    raise_issues("instance", instance->issues());
    instance->run();
    raise_issues("run", instance->issues());
    if (call.rows.empty()) {
        return;
    }
    const auto& task = instance->tasks()[0];
    std::vector<std::span<const double>> columns;
    if (!call.steady) {
        columns.push_back(task->voi());
    }
    for (size_t k = 0; k < task->stateCount(); ++k) {
        columns.push_back(task->state(k));
    }
    for (size_t k = 0; k < task->algebraicVariableCount(); ++k) {
        columns.push_back(task->algebraicVariable(k));
    }
    for (size_t k = 0; k < task->constantCount(); ++k) {
        columns.push_back(task->constant(k));
    }
    for (size_t k = 0; k < task->computedConstantCount(); ++k) {
        columns.push_back(task->computedConstant(k));
    }
    const size_t required = call.steady ? 1 : static_cast<size_t>(call.steps) + 1;
    const auto selected_column = [&](size_t index) {
        const auto column = columns.at(index);
        if (column.empty() || (column.size() != 1 && column.size() < required)) {
            throw std::runtime_error("OpenCOR returned an incomplete selected variable " +
                                     std::to_string(index));
        }
        return column;
    };
    for (size_t c = 0; c < selections.size(); ++c) {
        const auto& selection = selections[c];
        const auto write_column = [&](auto value) {
            for (const auto& row : call.rows) {
                output.data[row.destination * selections.size() + c] = value(row);
            }
        };
        if (selection.op == "time") {
            write_column([](const Row& row) { return row.time; });
            continue;
        }
        const auto a = selected_column(selection.value);
        const auto read = [&](std::span<const double> variable, const Row& row) {
            return variable[call.steady || variable.size() == 1 ? 0 : row.source];
        };
        if (selection.op == "=") {
            write_column([&](const Row& row) { return read(a, row); });
        } else {
            const auto b = selected_column(selection.compartment);
            if (selection.op == "*") {
                write_column([&](const Row& row) { return read(a, row) * read(b, row); });
            } else {
                write_column([&](const Row& row) { return read(a, row) / read(b, row); });
            }
        }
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

Values simulate_task(const Replay& replay, const std::vector<libOpenCOR::SedDocumentPtr>& documents) {
    Values result;
    result.rows = replay.rows;
    result.columns = replay.selections.size();
    result.data.resize(result.rows * result.columns);
    for (const auto& call : replay.calls) {
        run_document(documents[call.document], call, replay.selections, result);
    }
    return result;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 4) {
        std::cerr << USAGE << '\n';
        return 2;
    }
    try {
        const Replay replay = read_replay(argv[1], "timed");
        const Replay agreement = read_replay(argv[2], "agreement");
        if (agreement.task != replay.task) {
            throw std::runtime_error("OpenCOR phase replays belong to different tasks");
        }
        std::vector<libOpenCOR::SedDocumentPtr> documents;
        for (const auto& cellml : replay.documents) {
            documents.push_back(load_document(cellml));
        }
        // the output of the runs, from a replay which is not timed
        const auto output = simulate_task(replay, documents);
        const auto instantiate = rounds(replay.repetitions, 0, replay.rounds,
                                        [&] { load_document(replay.documents[0]); });
        const auto simulate = rounds(replay.repetitions, replay.warmups, replay.rounds,
                                     [&] { simulate_task(replay, documents); });
        std::vector<libOpenCOR::SedDocumentPtr> strict_documents;
        for (const auto& cellml : agreement.documents) {
            const auto found = std::find(replay.documents.begin(), replay.documents.end(), cellml);
            strict_documents.push_back(found == replay.documents.end() ? load_document(cellml) :
                                       documents[found - replay.documents.begin()]);
        }
        const auto strict_output = simulate_task(agreement, strict_documents);
        std::ofstream out(argv[3]);
        out << RESULT_SCHEMA << '\n';
        out << "version " << libOpenCOR::versionString() << '\n';
        write_rounds(out, "instantiate", instantiate);
        write_rounds(out, "simulate", simulate);
        const auto write_output = [&](const char* phase, const Values& values) {
            out << "phase " << phase << ' ' << values.rows << ' ' << values.columns << '\n';
            for (size_t r = 0; r < values.rows; ++r) {
                for (size_t c = 0; c < values.columns; ++c) {
                    out << (c ? " " : "") << hexadecimal(values.data[r * values.columns + c]);
                }
                out << '\n';
            }
        };
        write_output("timed", output);
        write_output("agreement", strict_output);
        if (!out) {
            throw std::runtime_error(std::string("cannot write the result ") + argv[3]);
        }
    } catch (const std::exception& error) {
        std::cerr << "sbmlsim-compare-opencor: " << error.what() << '\n';
        return 1;
    }
    return 0;
}
