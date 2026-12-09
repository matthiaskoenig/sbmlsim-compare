// sbmlsim-compare-copasi: the C++ path of COPASI of the native benchmark of sbmlsim-compare.
//
//   sbmlsim-compare-copasi REPLAY RESULT
//
// REPLAY is the replay `python -m sbmlsim_compare native python` writes for a task beside it
// (`copasi.replay`, `sbmlsim_compare.native.copasi_path`): the SBML COPASI imported, the
// parameters of LSODA the Python path set, the complete initial state of the math container as
// the model was loaded, the initial values the pre-initialization of the plan sets, the common
// name and the factor of every column of the output, and the run (its start, its end, the
// duration of COPASI and its output times). Every number is a hexadecimal float, so a value
// crosses the two paths bitwise.
//
// The harness makes the same calls into COPASI as the Python path of a timed simulation
// (`sbmlsim_compare.simulator.executor_copasi`), against a build of COPASI from the source of
// the wheel the Python path runs (`native/copasi/build_copasi.sh`), so the two paths run one
// source and the comparison measures the bindings and nothing else. It measures the import of
// the SBML (`load`) and the initialization and the run (`simulate`) as the other paths do: the
// median of rounds, each the median of its timed calls. RESULT gets the version COPASI reports
// of itself, the time of every round and the rows of one simulation.
//
// The exit code is 0 when the replay ran, 1 for a replay which cannot be read or a run COPASI
// failed and 2 for a bad command line.

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <functional>
#include <iostream>
#include <set>
#include <utility>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

// the global `pRootContainer` of COPASI is defined in its header under this flag, which the
// program which holds it defines, as the command line of COPASI and its bindings do
#define COPASI_MAIN
#include <copasi/copasi.h>

#include <copasi/CopasiDataModel/CDataModel.h>
#include <copasi/core/CDataObject.h>
#include <copasi/core/CRegisteredCommonName.h>
#include <copasi/core/CRootContainer.h>
#include <copasi/math/CMathContainer.h>
#include <copasi/model/CModel.h>
#include <copasi/model/CModelValue.h>
#include <copasi/report/CDataHandler.h>
#include <copasi/trajectory/CTrajectoryProblem.h>
#include <copasi/trajectory/CTrajectoryTask.h>
#include <copasi/utilities/CCopasiMessage.h>
#include <copasi/utilities/CCopasiMethod.h>
#include <copasi/utilities/CCopasiParameter.h>
#include <copasi/utilities/CCopasiTask.h>
#include <copasi/utilities/CVersion.h>

namespace {

const char* const USAGE = "usage: sbmlsim-compare-copasi REPLAY RESULT";
const char* const REPLAY_SCHEMA = "copasireplay/2";
const char* const RESULT_SCHEMA = "copasireplay-result/2";
const char* const HARNESS_VERSION = "2";

// A parameter of LSODA the Python path set, by its name in COPASI.
struct Parameter {
    std::string name;
    std::string kind;  // `double` or `uint`
    double value = 0.0;
};

// An initial value the pre-initialization of the plan sets.
struct Initial {
    std::string cn;    // the common name of the entity
    std::string kind;  // `value` or `concentration`
    double value = 0.0;
};

// A column of the output: the common name of its value and the factor it is multiplied by.
struct Column {
    std::string cn;
    double factor = 1.0;
};

// The parameters of LSODA of one simulation of the replay: the timed one, which the harness
// measures, and the one of the agreement with the engine core, which it runs once.
struct Phase {
    std::string name;
    std::vector<Parameter> method;
};

struct Replay {
    size_t repetitions = 0;
    size_t warmups = 0;
    size_t rounds = 0;
    std::string sbml;
    std::vector<Phase> phases;
    std::vector<double> loaded;
    std::vector<Initial> initial;
    std::vector<Column> columns;
    double start = 0.0;
    double end = 0.0;
    double duration = 0.0;
    std::vector<double> times;
};

double hex(const std::string& text) {
    char* end = nullptr;
    const double value = std::strtod(text.c_str(), &end);
    if (end == text.c_str() || *end != '\0') {
        throw std::runtime_error("not a number: " + text);
    }
    return value;
}

std::istringstream next_line(std::istream& in) {
    std::string line;
    if (!std::getline(in, line)) {
        throw std::runtime_error("the replay ends early");
    }
    return std::istringstream(line);
}

// The rest of a line after its words, the common name of an object, which may hold blanks.
std::string rest(std::istringstream& line) {
    std::string tail;
    std::getline(line >> std::ws, tail);
    return tail;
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

std::string read_file(const std::string& path) {
    std::ifstream in(path, std::ios::binary);
    if (!in) {
        throw std::runtime_error("cannot read " + path);
    }
    std::ostringstream text;
    text << in.rdbuf();
    return text.str();
}

// The directory of a path, where the SBML of a replay lies beside it.
std::string directory_of(const std::string& path) {
    const size_t slash = path.find_last_of("/\\");
    return slash == std::string::npos ? std::string(".") : path.substr(0, slash + 1);
}

Replay read_replay(const std::string& path) {
    std::ifstream in(path);
    if (!in) {
        throw std::runtime_error("cannot read " + path);
    }
    Replay replay;
    std::string word;
    {
        std::istringstream line = next_line(in);
        line >> word;
        if (word != REPLAY_SCHEMA) {
            throw std::runtime_error("the replay is '" + word + "', not " + REPLAY_SCHEMA);
        }
    }
    {
        std::istringstream line = next_line(in);
        if (!(line >> word) || word != "measure" ||
            !(line >> replay.repetitions >> replay.warmups >> replay.rounds)) {
            throw std::runtime_error("expected 'measure <repetitions> <warmups> <rounds>'");
        }
    }
    size_t count = 0;
    // a method block per simulation, `method <phase> <count>`: the timed one and the one of
    // the agreement with the engine core, whose tolerances are the tighter ones
    for (size_t phase = 0; phase < 2; ++phase) {
        Phase found;
        {
            std::istringstream line = next_line(in);
            if (!(line >> word) || word != "method" || !(line >> found.name >> count)) {
                throw std::runtime_error("expected 'method <phase> <count>'");
            }
        }
        for (size_t k = 0; k < count; ++k) {
            std::istringstream line = next_line(in);
            Parameter parameter;
            std::string number;
            if (!(line >> word) || word != "parameter" ||
                !(line >> parameter.kind >> number)) {
                throw std::runtime_error("expected 'parameter <kind> <value> <name>'");
            }
            parameter.value = parameter.kind == "uint" ? std::strtod(number.c_str(), nullptr)
                                                       : hex(number);
            parameter.name = rest(line);
            found.method.push_back(parameter);
        }
        replay.phases.push_back(found);
    }
    {
        std::istringstream line = next_line(in);
        replay.loaded = numbers(line, "loaded");
    }
    {
        std::istringstream line = next_line(in);
        if (!(line >> word) || word != "initial" || !(line >> count)) {
            throw std::runtime_error("expected 'initial <count>'");
        }
    }
    for (size_t k = 0; k < count; ++k) {
        std::istringstream line = next_line(in);
        Initial initial;
        std::string number;
        if (!(line >> word) || word != "set" || !(line >> initial.kind >> number)) {
            throw std::runtime_error("expected 'set <kind> <value> <cn>'");
        }
        initial.value = hex(number);
        initial.cn = rest(line);
        replay.initial.push_back(initial);
    }
    {
        std::istringstream line = next_line(in);
        if (!(line >> word) || word != "select" || !(line >> count)) {
            throw std::runtime_error("expected 'select <count>'");
        }
    }
    for (size_t k = 0; k < count; ++k) {
        std::istringstream line = next_line(in);
        Column column;
        std::string number;
        if (!(line >> word) || word != "column" || !(line >> number)) {
            throw std::runtime_error("expected 'column <factor> <cn>'");
        }
        column.factor = hex(number);
        column.cn = rest(line);
        replay.columns.push_back(column);
    }
    {
        std::istringstream line = next_line(in);
        std::string a, b, c;
        if (!(line >> word) || word != "run" || !(line >> a >> b >> c)) {
            throw std::runtime_error("expected 'run <start> <end> <duration>'");
        }
        replay.start = hex(a);
        replay.end = hex(b);
        replay.duration = hex(c);
    }
    {
        std::istringstream line = next_line(in);
        replay.times = numbers(line, "times");
    }
    // the notes name the SBML beside the replay
    std::string line;
    while (std::getline(in, line)) {
        std::istringstream words(line);
        std::string key;
        words >> key;
        if (key == "sbml") {
            replay.sbml = directory_of(path) + rest(words);
        }
    }
    if (replay.sbml.empty()) {
        throw std::runtime_error("the replay names no SBML");
    }
    return replay;
}

// The model of COPASI of a replay: the SBML imported into a data model of its own.
CDataModel* import(const std::string& sbml) {
    CDataModel* dm = CRootContainer::addDatamodel();
    CCopasiMessage::clearDeque();
    if (!dm->importSBMLFromString(sbml)) {
        CRootContainer::removeDatamodel(dm);
        throw std::runtime_error("COPASI cannot import the model: " +
                                 CCopasiMessage::getAllMessageText());
    }
    return dm;
}

// The time course of a model, set up as the Python path sets it up.
CTrajectoryTask* prepare(CDataModel* dm, const Replay& replay) {
    CTrajectoryTask* task = dynamic_cast<CTrajectoryTask*>(&dm->getTaskList()->operator[](
        "Time-Course"));
    if (task == nullptr) {
        throw std::runtime_error("the model has no time course");
    }
    task->setMethodType(CTaskEnum::Method::deterministic);
    task->setUpdateModel(false);
    CTrajectoryProblem* problem = dynamic_cast<CTrajectoryProblem*>(task->getProblem());
    problem->setTimeSeriesRequested(false);
    problem->setStartInSteadyState(false);
    problem->setOutputStartTime(0.0);
    problem->setAutomaticStepSize(false);
    problem->setOutputEvent(false);
    std::ostringstream values;
    for (size_t k = 0; k < replay.times.size(); ++k) {
        char buffer[64];
        std::snprintf(buffer, sizeof buffer, "%.17g", replay.times[k]);
        values << (k == 0 ? "" : " ") << buffer;
    }
    problem->setValues(values.str());
    problem->setUseValues(true);
    problem->setDuration(replay.duration);
    return task;
}

// The parameters of LSODA of one simulation, set before it runs.
void set_method(CTrajectoryTask* task, const std::vector<Parameter>& parameters) {
    CCopasiMethod* method = task->getMethod();
    for (const Parameter& parameter : parameters) {
        CCopasiParameter* found = method->getParameter(parameter.name);
        if (found == nullptr) {
            throw std::runtime_error("LSODA has no parameter '" + parameter.name + "'");
        }
        if (parameter.kind == "uint") {
            found->setValue<unsigned C_INT32>(
                static_cast<unsigned C_INT32>(parameter.value));
        } else {
            found->setValue<C_FLOAT64>(parameter.value);
        }
    }
}

// The entity of a common name, whose initial value an initialization sets.
CModelEntity* entity_of(CDataModel* dm, const std::string& cn) {
    const CObjectInterface* object = dm->getObject(CCommonName(cn));
    CModelEntity* found =
        dynamic_cast<CModelEntity*>(const_cast<CObjectInterface*>(object));
    if (found == nullptr) {
        throw std::runtime_error("COPASI has no entity '" + cn + "'");
    }
    return found;
}

// The object of a column of the output, whose value every row reads.
const CObjectInterface* column_of(CDataModel* dm, const std::string& cn) {
    const CObjectInterface* object = dm->getObject(CCommonName(cn));
    if (object == nullptr) {
        throw std::runtime_error("COPASI has no value '" + cn + "'");
    }
    return object;
}

// Initialize the model, as `CopasiSBMLModel.initialize` does: the initial state as loaded is
// set back, the values of the pre-initialization are set as initial values, the initial values
// which depend on them are evaluated again, and the initial values become the current values.
void initialize(CDataModel* dm, const Replay& replay,
                const std::vector<CModelEntity*>& entities) {
    CModel* model = dm->getModel();
    CMathContainer& mc = model->getMathContainer();
    const CVectorCore<C_FLOAT64> loaded(replay.loaded.size(),
                                        const_cast<C_FLOAT64*>(replay.loaded.data()));
    mc.setCompleteInitialState(loaded);
    mc.pushInitialState();
    std::set<const CDataObject*> changed;
    for (size_t k = 0; k < replay.initial.size(); ++k) {
        CModelEntity* entity = entities[k];
        const Initial& initial = replay.initial[k];
        if (initial.kind == "concentration") {
            CMetab* species = dynamic_cast<CMetab*>(entity);
            if (species == nullptr) {
                throw std::runtime_error("'" + initial.cn + "' is no species");
            }
            species->setInitialConcentration(initial.value);
            changed.insert(
                dynamic_cast<const CDataObject*>(species->getInitialConcentrationReference()));
        } else {
            entity->setInitialValue(initial.value);
            changed.insert(
                dynamic_cast<const CDataObject*>(entity->getInitialValueReference()));
        }
    }
    if (!changed.empty()) {
        model->updateInitialValues(changed);
    }
    mc.applyInitialValues();
    mc.updateSimulatedValues(false);
    mc.updateTransientDataValues();
    mc.resetEventsFound();
}

// Run the time course once and, with `rows`, keep what it wrote.
void run(CDataModel* dm, CTrajectoryTask* task, const Replay& replay,
         const std::vector<CModelEntity*>& entities, std::vector<double>* rows) {
    initialize(dm, replay, entities);
    CDataHandler handler;
    for (const Column& column : replay.columns) {
        handler.addDuringName(CRegisteredCommonName(column.cn));
    }
    dm->addInterface(&handler);
    bool integrated = false;
    try {
        integrated = task->initialize(CCopasiTask::OUTPUT_DURING, dm, NULL) &&
                     task->process(false);
    } catch (...) {
        integrated = false;
    }
    task->restore(true);
    dm->removeInterface(&handler);
    if (!integrated) {
        throw std::runtime_error("COPASI failed to integrate the model: " +
                                 CCopasiMessage::getAllMessageText());
    }
    if (rows == nullptr) {
        return;
    }
    const std::vector<std::vector<C_FLOAT64> >& data = handler.getDuringData();
    rows->clear();
    for (const std::vector<C_FLOAT64>& row : data) {
        for (size_t k = 0; k < row.size() && k < replay.columns.size(); ++k) {
            rows->push_back(row[k] * replay.columns[k].factor);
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
            const std::chrono::duration<double> elapsed =
                std::chrono::steady_clock::now() - start;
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

void write_rounds(std::ostream& out, const std::string& name,
                  const std::vector<double>& values) {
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
    CRootContainer::init(0, NULL, false);
    try {
        const Replay replay = read_replay(argv[1]);
        const std::string sbml = read_file(replay.sbml);
        CDataModel* dm = import(sbml);
        CTrajectoryTask* task = prepare(dm, replay);
        std::vector<CModelEntity*> entities;
        for (const Initial& initial : replay.initial) {
            entities.push_back(entity_of(dm, initial.cn));
        }
        for (const Column& column : replay.columns) {
            (void)column_of(dm, column.cn);
        }
        // the rows of one run of every simulation, before the timed ones: the timed
        // simulation, which the rounds below measure, and the one of the agreement with the
        // engine core at its own tolerances, which runs once
        std::vector<std::pair<std::string, std::vector<double> > > phases;
        for (const Phase& phase : replay.phases) {
            set_method(task, phase.method);
            std::vector<double> rows;
            run(dm, task, replay, entities, &rows);
            phases.push_back(std::make_pair(phase.name, rows));
        }
        // the timed simulation is the first phase, whose settings the rounds measure
        set_method(task, replay.phases.at(0).method);
        const auto load = rounds(replay.repetitions, 0, replay.rounds, [&sbml] {
            CDataModel* imported = import(sbml);
            CRootContainer::removeDatamodel(imported);
        });
        const auto simulate = rounds(replay.repetitions, replay.warmups, replay.rounds,
                                     [dm, task, &replay, &entities] {
                                         run(dm, task, replay, entities, nullptr);
                                     });
        std::ofstream out(argv[2]);
        out << RESULT_SCHEMA << '\n'
            << "harness " << HARNESS_VERSION << '\n'
            << "version " << CVersion::VERSION.getVersion() << '\n';
        write_rounds(out, "load", load);
        write_rounds(out, "simulate", simulate);
        const size_t width = replay.columns.size();
        for (size_t p = 0; p < phases.size(); ++p) {
            const std::vector<double>& rows = phases[p].second;
            const size_t count = width == 0 ? 0 : rows.size() / width;
            out << "rows " << phases[p].first << ' ' << count << ' ' << width << '\n';
            for (size_t row = 0; row < count; ++row) {
                for (size_t k = 0; k < width; ++k) {
                    out << (k == 0 ? "" : " ") << hexadecimal(rows[row * width + k]);
                }
                out << '\n';
            }
        }
        if (!out) {
            throw std::runtime_error(std::string("cannot write ") + argv[2]);
        }
    } catch (const std::exception& err) {
        std::cerr << "sbmlsim-compare-copasi: " << err.what() << '\n';
        return 1;
    }
    return 0;
}
