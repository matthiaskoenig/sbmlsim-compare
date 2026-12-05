//! `sbmlsim-compare-native`: the Rust path of the native benchmark of sbmlsim-compare.
//!
//! ```text
//! sbmlsim-compare-native --out DIR TASK...
//! ```
//!
//! A task is a `task.json` of `python -m sbmlsim_compare native tasks`, a directory every task
//! below it. Every task is compiled, instantiated and simulated with the crates of
//! sbmlsim-core the python bindings are built from, the way the bindings do it for sbmlsim:
//! `sbmlsim_compiler::compile` with the compile options of the task, `Runtime::load` into the
//! runtime of the embedded engine (no deadline, the persistent cache of wasmtime, as
//! `sbmlsim.model.model_core.runtime`), one instance of the native engine
//! (`LoadedModel::instantiate_native`), and the request of `simulation/1` of the task on it.
//! Every phase is the median of its rounds, each the median of its timed calls, and the
//! measurement JSON of every task (`path: rust`) is written into
//! `DIR/<corpus>/core/rust/<model id>.json` with the output of every simulation of the task.
//!
//! The exit code is 0 when every task was measured (a model the engine refuses or fails on is
//! a measurement of its own), 1 for a task which cannot be read and 2 for a bad command line.

mod measurement;
mod task;
mod timing;

/// The allocator of the python bindings, mimalloc but on macOS (`crates/python/src/lib.rs` of
/// sbmlsim-core), so python minus rust is the python layer and not two allocators.
#[cfg(not(target_os = "macos"))]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

use std::path::PathBuf;
use std::process::ExitCode;

use sbmlsim_abi::SimulationResult;
use sbmlsim_compiler::CompileOptions;
use sbmlsim_host::{ModuleCache, Runtime};
use sha2::{Digest, Sha256};

use measurement::{Measured, Output, Provenance, Status, Timing};
use task::LoadedTask;

/// The usage of the command line.
const USAGE: &str = "usage: sbmlsim-compare-native --out DIR TASK...";

/// The command line.
struct Arguments {
    out: PathBuf,
    tasks: Vec<PathBuf>,
}

/// Reads the command line; `None` for `--version` and `--help`, which are answered.
fn arguments() -> Result<Option<Arguments>, String> {
    let mut out = None;
    let mut tasks = Vec::new();
    let mut given = std::env::args().skip(1);
    while let Some(argument) = given.next() {
        match argument.as_str() {
            "--out" => {
                out = Some(PathBuf::from(
                    given.next().ok_or("--out needs a directory")?,
                ));
            }
            "--version" => {
                let provenance = Provenance::of_build();
                println!(
                    "sbmlsim-compare-native {} on sbmlsim-core {} ({} {})",
                    provenance.version,
                    provenance.core_version,
                    provenance.core_revision,
                    provenance.core_commit
                );
                return Ok(None);
            }
            "-h" | "--help" => {
                println!("{USAGE}");
                return Ok(None);
            }
            other if other.starts_with('-') => return Err(format!("unknown option {other}")),
            other => tasks.push(PathBuf::from(other)),
        }
    }
    let out = out.ok_or("--out DIR is required")?;
    if tasks.is_empty() {
        return Err("no task given".to_string());
    }
    Ok(Some(Arguments { out, tasks }))
}

fn main() -> ExitCode {
    let arguments = match arguments() {
        Ok(Some(arguments)) => arguments,
        Ok(None) => return ExitCode::SUCCESS,
        Err(message) => {
            eprintln!("error: {message}\n{USAGE}");
            return ExitCode::from(2);
        }
    };
    let files = match task::files(&arguments.tasks) {
        Ok(files) => files,
        Err(message) => {
            eprintln!("error: {message}");
            return ExitCode::from(1);
        }
    };
    let provenance = Provenance::of_build();
    // one runtime per process, as `sbmlsim.model.model_core.runtime`: its creation compiles
    // the engine and its math library once and is timed once
    let started = std::time::Instant::now();
    let runtime = match Runtime::embedded_with_cache(ModuleCache::Default) {
        Ok(runtime) => runtime.with_execution_timeout(None),
        Err(error) => {
            eprintln!("error: the runtime of the engine cannot be created: {error:#}");
            return ExitCode::from(1);
        }
    };
    let runtime_seconds = started.elapsed().as_secs_f64();
    let mut code = ExitCode::SUCCESS;
    for file in files {
        let loaded = match task::read(&file) {
            Ok(loaded) => loaded,
            Err(message) => {
                eprintln!("error: {message}");
                code = ExitCode::from(1);
                continue;
            }
        };
        let measured = measure(&runtime, &loaded, runtime_seconds);
        let document = measurement::document(&loaded.task, &measured, &provenance);
        match measurement::write(&document, &loaded.task, &arguments.out) {
            Ok(path) => println!("{}", path.display()),
            Err(message) => {
                eprintln!("error: {message}");
                code = ExitCode::from(1);
            }
        }
    }
    code
}

/// Measures a task: the compilation, the instantiation and the timed simulation, and the
/// output of every simulation of the task. A model the compiler refuses is `unsupported`, a
/// load or a simulation which fails is `failed`, with what was measured before it.
fn measure(runtime: &Runtime, loaded: &LoadedTask, runtime_seconds: f64) -> Measured {
    let task = &loaded.task;
    let config = task.measure;
    let mut measured = Measured {
        status: Status::Ok,
        timings: vec![("runtime".to_string(), timing(vec![runtime_seconds], 1, 0))],
        outputs: Vec::new(),
    };
    let options = CompileOptions {
        optimize: task.compile.optimize,
        jacobian: task.compile.jacobian,
        parameter_jacobian: task.compile.parameter_jacobian,
        driven: Vec::new(),
    };
    let compiled = match sbmlsim_compiler::compile(&loaded.sbml, &options) {
        Ok(compiled) => compiled,
        Err(error) => {
            measured.status = Status::Unsupported(format!(
                "The engine 'core' cannot compile the model '{}': {error}",
                task.model.id
            ));
            return measured;
        }
    };
    if std::env::var_os("SBMLSIM_COMPARE_PROFILE_STATS").is_some() {
        eprintln!(
            "profile-jacobian {}",
            serde_json::json!({"jacobian": compiled.description.jacobian, "states": compiled.description.states.len(), "wasm_sha256": task::hex(&Sha256::digest(&compiled.wasm))})
        );
    }
    let rounds = timing::rounds(config.repetitions, 0, config.rounds, || {
        let _ = sbmlsim_compiler::compile(&loaded.sbml, &options);
    });
    measured
        .timings
        .push(("compile".to_string(), timing(rounds, config.repetitions, 0)));
    let model = match runtime.load(&compiled.wasm, &compiled.description) {
        Ok(model) => model,
        Err(error) => {
            measured.status = Status::Failed(format!(
                "The engine 'core' cannot load the model '{}': {error:#}",
                task.model.id
            ));
            return measured;
        }
    };
    let rounds = timing::rounds(config.repetitions, 0, config.rounds, || {
        let _ = runtime.load(&compiled.wasm, &compiled.description);
    });
    measured.timings.push((
        "instantiate".to_string(),
        timing(rounds, config.repetitions, 0),
    ));
    let mut instance = match model.instantiate_native() {
        Ok(instance) => instance,
        Err(error) => {
            measured.status = Status::Failed(format!(
                "The engine 'core' failed to make an instance of the model '{}': {error:#}",
                task.model.id
            ));
            return measured;
        }
    };
    // the output of every simulation, the timed one first, before the timed calls: a request
    // the engine fails on is not timed
    for (name, simulation) in ordered(task) {
        match instance.simulate(&simulation.request) {
            Ok(result) => {
                if std::env::var_os("SBMLSIM_COMPARE_PROFILE_STATS").is_some() {
                    eprintln!(
                        "profile-stats {}",
                        serde_json::json!({
                            "model": task.model.id, "phase": name, "stats": instance.stats()
                        })
                    );
                }
                measured.outputs.push((name.clone(), output_of(result)));
            }

            Err(error) => {
                measured.status = Status::Failed(format!(
                    "The simulation '{name}' of the model '{}' failed: {error}",
                    task.model.id
                ));
                return measured;
            }
        }
    }
    let request = &task.simulations[task::TIMED].request;
    let rounds = timing::rounds(config.repetitions, config.warmups, config.rounds, || {
        let _ = instance.simulate(request);
    });
    measured.timings.push((
        "simulate".to_string(),
        timing(rounds, config.repetitions, config.warmups),
    ));
    measured
}

/// The simulations of a task, the timed one first and the others in the order of their names.
fn ordered(task: &task::Task) -> Vec<(&String, &task::Simulation)> {
    let mut found: Vec<_> = task.simulations.iter().collect();
    found.sort_by_key(|(name, _)| (name.as_str() != task::TIMED, name.as_str()));
    found
}

fn timing(rounds: Vec<f64>, calls: usize, warmups: usize) -> Timing {
    Timing {
        rounds,
        calls,
        warmups,
    }
}

fn output_of(result: SimulationResult) -> Output {
    Output {
        columns: result.columns,
        n_rows: result.n_rows,
        values: result.values,
    }
}

#[cfg(test)]
mod tests {
    use std::path::Path;

    use serde_json::Value;

    use super::*;

    fn data() -> PathBuf {
        Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/data/native")
    }

    fn json(path: &Path) -> Value {
        serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap()
    }

    /// The values of an output of a measurement, a value which is not finite by its name.
    fn values(output: &Value) -> Vec<u64> {
        output["values"]
            .as_array()
            .unwrap()
            .iter()
            .flat_map(|row| row.as_array().unwrap().iter())
            .map(|value| match value {
                Value::String(name) if name == "NaN" => f64::NAN.to_bits(),
                Value::String(name) if name == "Infinity" => f64::INFINITY.to_bits(),
                Value::String(name) if name == "-Infinity" => f64::NEG_INFINITY.to_bits(),
                number => number.as_f64().unwrap().to_bits(),
            })
            .collect()
    }

    #[test]
    fn a_task_is_measured_into_a_valid_measurement_with_the_output_of_the_python_path() {
        let loaded = task::read(&data().join("tasks/benchmark/repressilator/task.json")).unwrap();
        let runtime = Runtime::embedded_with_cache(ModuleCache::Disabled)
            .unwrap()
            .with_execution_timeout(None);
        let measured = measure(&runtime, &loaded, 0.0);
        assert_eq!(measured.status, Status::Ok);
        let phases: Vec<&str> = measured
            .timings
            .iter()
            .map(|(name, _)| name.as_str())
            .collect();
        assert_eq!(phases, ["runtime", "compile", "instantiate", "simulate"]);
        let document = measurement::document(&loaded.task, &measured, &Provenance::of_build());

        // the document is a measurement of the schema of the package
        let schema = json(
            &Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("../../src/sbmlsim_compare/resources/measurement-1.schema.json"),
        );
        let validator = jsonschema::validator_for(&schema).unwrap();
        let errors: Vec<String> = validator
            .iter_errors(&document)
            .map(|e| e.to_string())
            .collect();
        assert!(errors.is_empty(), "{errors:?}");
        assert_eq!(document["path"], "rust");
        assert_eq!(
            document["task"]["sha256"],
            Value::from(loaded.task.sha256.clone())
        );

        // the outputs are the ones of the python path of the same task, bit for bit
        let python = json(&data().join("measurements/benchmark/core/python/repressilator.json"));
        for name in ["timed", "agreement"] {
            assert_eq!(
                document["outputs"][name]["columns"],
                python["outputs"][name]["columns"]
            );
            assert_eq!(
                values(&document["outputs"][name]),
                values(&python["outputs"][name]),
                "{name}"
            );
        }

        // and the document is written where the package reads it
        let out =
            std::env::temp_dir().join(format!("sbmlsim-compare-native-out-{}", std::process::id()));
        let path = measurement::write(&document, &loaded.task, &out).unwrap();
        assert!(path.ends_with("benchmark/core/rust/repressilator.json"));
        assert_eq!(json(&path)["model"]["id"], "repressilator");
    }

    #[test]
    fn a_dosed_task_is_measured_with_the_output_of_the_python_path() {
        // the request carries changes at absolute times: the engine applies them
        let loaded = task::read(&data().join("tasks/dosing/midazolam_repeated/task.json")).unwrap();
        assert_eq!(
            loaded.task.simulations[task::TIMED].request.changes.len(),
            3
        );
        let runtime = Runtime::embedded_with_cache(ModuleCache::Disabled)
            .unwrap()
            .with_execution_timeout(None);
        let measured = measure(&runtime, &loaded, 0.0);
        assert_eq!(measured.status, Status::Ok);
        let document = measurement::document(&loaded.task, &measured, &Provenance::of_build());
        let python = json(&data().join("measurements/dosing/core/python/midazolam_repeated.json"));
        for name in ["timed", "agreement"] {
            assert_eq!(
                values(&document["outputs"][name]),
                values(&python["outputs"][name]),
                "{name}"
            );
        }
    }

    #[test]
    fn a_model_the_compiler_refuses_is_unsupported() {
        let mut loaded =
            task::read(&data().join("tasks/benchmark/repressilator/task.json")).unwrap();
        loaded.sbml = "<sbml/>".to_string();
        let runtime = Runtime::embedded_with_cache(ModuleCache::Disabled)
            .unwrap()
            .with_execution_timeout(None);
        let measured = measure(&runtime, &loaded, 0.0);
        assert!(
            matches!(measured.status, Status::Unsupported(ref m) if m.contains("cannot compile"))
        );
        assert!(measured.outputs.is_empty());
    }
}
