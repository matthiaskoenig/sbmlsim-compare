//! `sbmlsim-compare-native`: the Rust path of the native benchmark of sbmlsim-compare.
//!
//! ```text
//! sbmlsim-compare-native --out DIR TASK...
//! ```
//!
//! Each task runs its generated C model and the Rust engine with native SUNDIALS.
//! The process compiles each model in a private empty cache, instantiates the
//! resulting shared library and submits each original simulation request.
//! Unsupported models produce an explicit outcome.
//!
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

use std::path::{Path, PathBuf};
use std::process::ExitCode;

use sbmlsim_abi::SimulationResult;
use sbmlsim_c::{BuildOptions, CModel, CSource, Library};
use sbmlsim_engine::Engine;
use sha2::{Digest, Sha256};

use measurement::{Measured, Output, Provenance, Status, Timing};
use task::LoadedTask;

/// The usage of the command line.
const USAGE: &str = "usage: sbmlsim-compare-native --out DIR TASK...
       sbmlsim-compare-native --export-native-source --out FILE TASK
       sbmlsim-compare-native --native-source FILE --out DIR TASK";

/// The command line.
struct Arguments {
    out: PathBuf,
    tasks: Vec<PathBuf>,
    native_source: Option<PathBuf>,
    export_source: bool,
}

/// Reads the command line; `None` for `--version` and `--help`, which are answered.
fn arguments() -> Result<Option<Arguments>, String> {
    let mut out = None;
    let mut tasks = Vec::new();
    let mut native_source = None;
    let mut export_source = false;
    let mut given = std::env::args().skip(1);
    while let Some(argument) = given.next() {
        match argument.as_str() {
            "--out" => {
                out = Some(PathBuf::from(
                    given.next().ok_or("--out needs a directory")?,
                ));
            }
            "--export-native-source" => export_source = true,
            "--native-source" => {
                native_source = Some(PathBuf::from(
                    given
                        .next()
                        .ok_or("--native-source requires an exported JSON file")?,
                ))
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
    if export_source && native_source.is_some() {
        return Err("cannot export and replay native source together".into());
    }
    Ok(Some(Arguments {
        out,
        tasks,
        native_source,
        export_source,
    }))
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
    if (arguments.native_source.is_some() || arguments.export_source) && files.len() != 1 {
        eprintln!("native source export or replay requires exactly one task");
        return ExitCode::from(2);
    }
    let provenance = Provenance::of_build();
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
        if arguments.export_source {
            if let Err(message) = export_source(&loaded, &arguments.out) {
                eprintln!("{message}");
                return ExitCode::from(1);
            }
            continue;
        }
        let measured = measure(&loaded, arguments.native_source.as_deref());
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
fn measure(loaded: &LoadedTask, native_source: Option<&Path>) -> Measured {
    let mut measured = Measured {
        status: Status::Ok,
        timings: Vec::new(),
        outputs: Vec::new(),
        native_model: None,
        core_stats: Default::default(),
    };
    if let Err(status) = measure_native(loaded, &mut measured, native_source) {
        measured.status = status;
    }
    measured
}

fn generate_source(loaded: &LoadedTask) -> Result<CSource, Status> {
    let task = &loaded.task;
    let document = sbmlsim_sbml::read(&loaded.sbml).map_err(|e| {
        Status::Unsupported(format!(
            "The native C compiler cannot compile {}: {e}",
            task.model.id
        ))
    })?;
    sbmlsim_c::generate_document_with_options(
        &document,
        &[],
        task.compile.optimize,
        task.compile.jacobian,
        task.compile.parameter_jacobian,
    )
    .map_err(|e| {
        Status::Unsupported(format!(
            "The native C compiler cannot compile '{}': {e}",
            task.model.id
        ))
    })
}

#[derive(serde::Serialize, serde::Deserialize)]
struct NativeSource {
    task_sha256: String,
    producer_commit: String,
    source_sha256: String,
    code: String,
    description: sbmlsim_abi::ModelDescription,
}

fn export_source(loaded: &LoadedTask, file: &Path) -> Result<(), String> {
    let source = generate_source(loaded).map_err(|status| format!("{status:?}"))?;
    let artifact = NativeSource {
        task_sha256: loaded.task.sha256.clone(),
        producer_commit: Provenance::of_build().core_commit,
        source_sha256: task::hex(&Sha256::digest(source.code.as_bytes())),
        code: source.code,
        description: source.description,
    };
    let bytes = serde_json::to_vec(&artifact).map_err(|error| error.to_string())?;
    std::fs::write(file, bytes).map_err(|error| error.to_string())
}

fn read_native_source(file: &Path, task_sha256: &str) -> Result<CSource, String> {
    let bytes = std::fs::read(file).map_err(|error| error.to_string())?;
    let artifact: NativeSource =
        serde_json::from_slice(&bytes).map_err(|error| error.to_string())?;
    if artifact.task_sha256 != task_sha256
        || artifact.source_sha256 != task::hex(&Sha256::digest(artifact.code.as_bytes()))
    {
        return Err("Native source does not match the task or source digest".into());
    }
    Ok(CSource {
        code: artifact.code,
        description: artifact.description,
    })
}

fn measure_native(
    loaded: &LoadedTask,
    measured: &mut Measured,
    native_source: Option<&Path>,
) -> Result<(), Status> {
    let task = &loaded.task;
    let config = task.measure;
    let fail = |e: String| Status::Failed(format!("Native C model '{}': {e}", task.model.id));
    let cache = tempfile::tempdir().map_err(|e| fail(e.to_string()))?;
    let mut options = BuildOptions::from_env().map_err(|e| fail(e.to_string()))?;
    options.cache_dir = cache.path().to_path_buf();
    let start = std::time::Instant::now();
    let source = match native_source {
        Some(file) => read_native_source(file, &task.sha256).map_err(fail)?,
        None => generate_source(loaded)?,
    };
    let library = Library::build_with(&source.code, &options).map_err(|e| fail(e.to_string()))?;
    if native_source.is_none() {
        measured.timings.push((
            "compile".into(),
            timing(vec![start.elapsed().as_secs_f64()], 1, 0),
        ));
    }

    let mut cc = options.compiler.split_whitespace();
    let compiler = std::process::Command::new(cc.next().expect("BuildOptions provides a compiler"))
        .args(cc)
        .arg("--version")
        .output()
        .map_err(|e| fail(e.to_string()))?;
    if !compiler.status.success() {
        return Err(fail("Could not identify the C compiler".into()));
    }
    let binary = std::fs::read(library.path()).map_err(|e| fail(e.to_string()))?;
    let source_sha = task::hex(&Sha256::digest(source.code.as_bytes()));
    measured.native_model = Some(serde_json::json!({
        "source_sha256": source_sha,
        "library_sha256": task::hex(&Sha256::digest(binary)),
        "library_path": library.path(),
        "compiler": format!("{}: {}", options.compiler, String::from_utf8_lossy(&compiler.stdout).lines().next().unwrap_or_default()),
        "compiler_flags": sbmlsim_c::FLAGS,
    }));
    if std::env::var_os("SBMLSIM_COMPARE_PROFILE_STATS").is_some() {
        eprintln!(
            "profile-jacobian {}",
            serde_json::json!({
                "jacobian": source.description.jacobian, "states": source.description.states.len(),
                "source_sha256": source_sha
            })
        );
    }
    let instantiate = || -> Result<Engine, Status> {
        let model =
            CModel::new(library.clone(), &source.description).map_err(|e| fail(e.to_string()))?;
        Engine::new(Box::new(model), source.description.clone()).map_err(|e| fail(e.to_string()))
    };
    let mut instance = instantiate()?;
    let rounds = timing::rounds(config.repetitions, 0, config.rounds, || {
        instantiate().map(drop)
    })?;
    measured
        .timings
        .push(("instantiate".into(), timing(rounds, config.repetitions, 0)));
    // the output of every simulation, the timed one first, before the timed calls: a request
    // the engine fails on is not timed
    for (name, simulation) in ordered(task) {
        match instance.simulate(&simulation.request) {
            Ok(result) => {
                measured
                    .core_stats
                    .insert(name.clone(), serde_json::json!(instance.stats()));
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
                return Err(Status::Failed(format!(
                    "The simulation '{name}' of the model '{}' failed: {error}",
                    task.model.id
                )));
            }
        }
    }
    let request = &task.simulations[task::TIMED].request;
    let rounds = timing::rounds(config.repetitions, config.warmups, config.rounds, || {
        instance
            .simulate(request)
            .map(drop)
            .map_err(|e| fail(e.to_string()))
    })?;
    measured.timings.push((
        "simulate".to_string(),
        timing(rounds, config.repetitions, config.warmups),
    ));
    Ok(())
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

    fn check_fixture(actual: &Value, expected: &Value) {
        assert_eq!(actual["task"]["sha256"], expected["task"]["sha256"]);
        assert_eq!(expected["engine"]["model_backend"], "native-c");
        let build = &actual["environment"]["native_model"];
        let archived = &expected["environment"]["native_model"];
        assert_eq!(build["source_sha256"], archived["source_sha256"]);
        let exact = build["library_sha256"].as_str().unwrap()
            == archived["library_sha256"].as_str().unwrap();
        if exact {
            assert!(actual["simulation"]["core_stats"].is_object());
            assert_eq!(
                actual["simulation"]["core_stats"],
                expected["simulation"]["core_stats"]
            );
        }
        for phase in ["timed", "agreement"] {
            check_output(
                &actual["outputs"][phase],
                &expected["outputs"][phase],
                exact,
            );
        }
    }

    fn check_output(actual: &Value, expected: &Value, exact: bool) {
        assert_eq!(actual["columns"], expected["columns"]);
        let cols = actual["columns"].as_array().unwrap();
        let actual = actual["values"].as_array().unwrap();
        let expected = expected["values"].as_array().unwrap();
        assert_eq!(actual.len(), expected.len());
        assert!(!actual.is_empty());
        for rows in actual.iter().chain(expected) {
            assert_eq!(rows.as_array().unwrap().len(), cols.len());
        }
        for (i, col) in cols.iter().enumerate() {
            if col == "time" {
                assert!(actual.iter().zip(expected).all(|(a, b)| a[i] == b[i]));
            } else if exact {
                assert!(
                    actual
                        .iter()
                        .zip(expected)
                        .all(|(a, b)| a[i].as_f64().unwrap().to_bits()
                            == b[i].as_f64().unwrap().to_bits()),
                    "{col}"
                );
            } else {
                let scale = expected
                    .iter()
                    .map(|r| r[i].as_f64().unwrap().abs())
                    .fold(0.0, f64::max);
                let limit = if scale > 0.0 { 2.7e-7 * scale } else { 1e-12 };
                for (a, b) in actual.iter().zip(expected) {
                    assert!(
                        (a[i].as_f64().unwrap() - b[i].as_f64().unwrap()).abs() <= limit,
                        "{col}"
                    );
                }
            }
        }
    }

    #[test]
    fn a_task_is_measured_into_a_valid_measurement_with_the_output_of_the_python_path() {
        let loaded = task::read(&data().join("tasks/benchmark/repressilator/task.json")).unwrap();
        let measured = measure(&loaded, None);
        assert_eq!(measured.status, Status::Ok);
        let phases: Vec<&str> = measured
            .timings
            .iter()
            .map(|(name, _)| name.as_str())
            .collect();
        assert_eq!(phases, ["compile", "instantiate", "simulate"]);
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

        assert_eq!(document["engine"]["model_backend"], "native-c");
        assert_eq!(document["engine"]["integrator_backend"], "native");
        let native = &document["environment"]["native_model"];
        for field in ["library_sha256", "source_sha256"] {
            assert_eq!(native[field].as_str().unwrap().len(), 64);
        }
        assert_eq!(
            native["compiler_flags"],
            serde_json::json!(sbmlsim_c::FLAGS)
        );
        let python = json(&data().join("measurements/benchmark/core/python/repressilator.json"));
        check_fixture(&document, &python);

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
        let measured = measure(&loaded, None);
        assert_eq!(measured.status, Status::Ok);
        let document = measurement::document(&loaded.task, &measured, &Provenance::of_build());
        let python = json(&data().join("measurements/dosing/core/python/midazolam_repeated.json"));
        check_fixture(&document, &python);
    }

    #[test]
    fn a_delay_model_runs_natively_using_its_history() {
        let mut loaded =
            task::read(&data().join("tasks/benchmark/repressilator/task.json")).unwrap();
        loaded.sbml = r#"<sbml xmlns="http://www.sbml.org/sbml/level3/version2/core" level="3" version="2">
          <model id="delay"><listOfParameters><parameter id="x" value="1" constant="false"/></listOfParameters>
          <listOfRules><rateRule variable="x"><math xmlns="http://www.w3.org/1998/Math/MathML">
          <apply><csymbol encoding="text" definitionURL="http://www.sbml.org/sbml/symbols/delay">delay</csymbol>
          <ci>x</ci><cn>1</cn></apply></math></rateRule></listOfRules></model></sbml>"#.into();
        for simulation in loaded.task.simulations.values_mut() {
            simulation.request = serde_json::from_value(serde_json::json!({
                "contract": "simulation/1", "start":0.0, "end":0.5,
                "output":{"times":[0.0,0.5]}, "selections":["time","x"],
                "preinit":[], "changes":[], "settings":sbmlsim_abi::IntegratorSettings::default(),
            }))
            .unwrap();
        }
        loaded.task.measure.repetitions = 1;
        loaded.task.measure.rounds = 1;
        loaded.task.measure.warmups = 0;
        let measured = measure(&loaded, None);
        assert_eq!(measured.status, Status::Ok);
        assert!(measured.native_model.is_some());
        for (_, output) in measured.outputs {
            let final_x = output.values.last().unwrap();
            assert!((final_x - 1.5).abs() < 1e-10);
        }
    }

    #[test]
    fn native_source_replays_the_same_model_and_verifies_task_and_code() {
        let task = task::read(&data().join("tasks/benchmark/repressilator/task.json")).unwrap();
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("source.json");
        export_source(&task, &path).unwrap();
        let original = generate_source(&task).unwrap();
        let replay = read_native_source(&path, &task.task.sha256).unwrap();
        assert_eq!(original, replay);
        assert!(read_native_source(&path, "other task").is_err());
        let mut tampered = json(&path);
        tampered["code"] = Value::String(String::new());
        std::fs::write(&path, serde_json::to_vec(&tampered).unwrap()).unwrap();
        assert!(read_native_source(&path, &task.task.sha256).is_err());
    }

    #[test]
    fn a_model_the_compiler_refuses_is_unsupported() {
        let mut loaded =
            task::read(&data().join("tasks/benchmark/repressilator/task.json")).unwrap();
        loaded.sbml = "<sbml/>".to_string();
        let measured = measure(&loaded, None);
        assert!(
            matches!(measured.status, Status::Unsupported(ref m) if m.contains("cannot compile"))
        );
        assert!(measured.outputs.is_empty());
    }
}
