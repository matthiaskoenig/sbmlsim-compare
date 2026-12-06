//! The task of the native benchmark, `nativetask/1`, which `python -m sbmlsim_compare native
//! tasks` writes: the SBML the engine compiles, the compile options, the measurement
//! configuration and the requests of `simulation/1` the python path sends.

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

use sbmlsim_abi::{JacobianChoice, SimulationRequest};
use serde::Deserialize;
use serde_json::Value;
use sha2::{Digest, Sha256};

/// The version of the task.
pub const TASK_SCHEMA: &str = "nativetask/1";

/// The name of the file of a task in its directory.
pub const TASK_FILE: &str = "task.json";

/// The simulation which is timed, at the settings of a run.
pub const TIMED: &str = "timed";

/// The corpus a task belongs to.
#[derive(Debug, Clone, Deserialize)]
pub struct Corpus {
    pub name: String,
    pub version: String,
}

/// The model of a task, as the measurement names it.
#[derive(Debug, Clone, Deserialize)]
pub struct Model {
    pub id: String,
    pub source: String,
    pub sha256: Option<String>,
    #[serde(default)]
    pub tags: Vec<String>,
}

/// The SBML the engine compiles, a file next to the task.
#[derive(Debug, Clone, Deserialize)]
pub struct Sbml {
    pub file: String,
    pub sha256: String,
}

/// The options of the compiler, the ones the python path compiles with.
#[derive(Debug, Clone, Deserialize)]
pub struct Compile {
    pub optimize: bool,
    pub jacobian: JacobianChoice,
    pub parameter_jacobian: bool,
}

/// How a phase is measured: the rounds, each the median of its timed calls.
#[derive(Debug, Clone, Copy, Deserialize)]
pub struct Measure {
    pub repetitions: usize,
    pub warmups: usize,
    pub rounds: usize,
}

/// A simulation of a task: its request of `simulation/1`.
#[derive(Debug, Clone, Deserialize)]
pub struct Simulation {
    pub request: SimulationRequest,
}

/// A task, the fields the Rust path reads; the others are the C++ path's.
#[derive(Debug, Clone, Deserialize)]
pub struct Task {
    pub schema: String,
    pub sha256: String,
    /// The file of the task relative to the directory of the tasks.
    pub file: String,
    pub corpus: Corpus,
    pub model: Model,
    pub sbml: Sbml,
    pub compile: Compile,
    pub measure: Measure,
    /// The simulation as the measurement records it, copied into the measurement.
    pub simulation: Value,
    /// The simulations by name, `timed` and `agreement`.
    pub simulations: BTreeMap<String, Simulation>,
}

/// A task read from its file, with the SBML it compiles.
#[derive(Debug, Clone)]
pub struct LoadedTask {
    pub task: Task,
    /// The text of the SBML.
    pub sbml: String,
}

/// Reads a task and its SBML, checking the version, the sha256 of the SBML and that the task
/// has a timed simulation.
pub fn read(path: &Path) -> Result<LoadedTask, String> {
    let text = fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let task: Task = serde_json::from_str(&text).map_err(|e| format!("{}: {e}", path.display()))?;
    if task.schema != TASK_SCHEMA {
        return Err(format!(
            "{}: the task is '{}', not '{TASK_SCHEMA}'",
            path.display(),
            task.schema
        ));
    }
    if !task.simulations.contains_key(TIMED) {
        return Err(format!(
            "{}: the task has no simulation '{TIMED}'",
            path.display()
        ));
    }
    let sbml_path = path
        .parent()
        .unwrap_or(Path::new("."))
        .join(&task.sbml.file);
    let bytes = fs::read(&sbml_path).map_err(|e| format!("{}: {e}", sbml_path.display()))?;
    let digest = hex(&Sha256::digest(&bytes));
    if digest != task.sbml.sha256 {
        return Err(format!(
            "{}: the sha256 of the SBML is {digest}, the task names {}",
            sbml_path.display(),
            task.sbml.sha256
        ));
    }
    let sbml = String::from_utf8(bytes).map_err(|e| format!("{}: {e}", sbml_path.display()))?;
    Ok(LoadedTask { task, sbml })
}

/// The task files of the arguments: a file is a task, a directory every `task.json` below it,
/// in the order of their paths.
pub fn files(arguments: &[PathBuf]) -> Result<Vec<PathBuf>, String> {
    let mut found = Vec::new();
    for argument in arguments {
        if argument.is_dir() {
            let mut below = Vec::new();
            walk(argument, &mut below)?;
            below.sort();
            found.extend(below);
        } else if argument.is_file() {
            found.push(argument.clone());
        } else {
            return Err(format!("{}: no task and no directory", argument.display()));
        }
    }
    Ok(found)
}

fn walk(directory: &Path, found: &mut Vec<PathBuf>) -> Result<(), String> {
    let entries = fs::read_dir(directory).map_err(|e| format!("{}: {e}", directory.display()))?;
    for entry in entries {
        let path = entry.map_err(|e| e.to_string())?.path();
        if path.is_dir() {
            walk(&path, found)?;
        } else if path.file_name().is_some_and(|name| name == TASK_FILE) {
            found.push(path);
        }
    }
    Ok(())
}

/// The lowercase hexadecimal digits of bytes.
pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The task of the repressilator the tests of the package share.
    pub(crate) fn fixture() -> PathBuf {
        Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../tests/data/native/tasks/benchmark/repressilator")
            .join(TASK_FILE)
    }

    /// A copy of the fixture in a directory of its own, the task changed by a function.
    fn changed(name: &str, change: impl Fn(&mut Value)) -> PathBuf {
        let directory = std::env::temp_dir().join(format!(
            "sbmlsim-compare-native-{name}-{}",
            std::process::id()
        ));
        fs::create_dir_all(&directory).unwrap();
        let source = fixture();
        fs::copy(
            source.with_file_name("model.xml"),
            directory.join("model.xml"),
        )
        .unwrap();
        let mut task: Value = serde_json::from_str(&fs::read_to_string(&source).unwrap()).unwrap();
        change(&mut task);
        let path = directory.join(TASK_FILE);
        fs::write(&path, serde_json::to_string(&task).unwrap()).unwrap();
        path
    }

    #[test]
    fn a_task_is_read_with_its_sbml_and_its_requests() {
        let loaded = read(&fixture()).unwrap();
        let task = &loaded.task;
        assert_eq!(task.schema, TASK_SCHEMA);
        assert_eq!(task.file, "benchmark/repressilator/task.json");
        assert_eq!(task.corpus.name, "benchmark");
        assert_eq!(task.model.id, "repressilator");
        assert_eq!(task.compile.jacobian, JacobianChoice::Auto);
        assert!(task.compile.optimize && !task.compile.parameter_jacobian);
        assert_eq!(
            (
                task.measure.repetitions,
                task.measure.warmups,
                task.measure.rounds
            ),
            (20, 3, 5)
        );
        assert_eq!(
            task.simulations
                .keys()
                .map(String::as_str)
                .collect::<Vec<_>>(),
            ["agreement", "timed"]
        );
        let request = &task.simulations[TIMED].request;
        assert_eq!(request.contract, "simulation/1");
        assert_eq!(request.end, 100.0);
        assert!(loaded.sbml.contains("<sbml"));
        assert_eq!(task.sha256.len(), 64);
    }

    #[test]
    fn an_sbml_which_is_not_the_one_of_the_task_is_refused() {
        let path = changed("sbml", |task| {
            task["sbml"]["sha256"] = Value::from("0".repeat(64))
        });
        let error = read(&path).unwrap_err();
        assert!(error.contains("the sha256 of the SBML"), "{error}");
    }

    #[test]
    fn a_task_of_another_version_or_without_a_timed_simulation_is_refused() {
        let path = changed("schema", |task| {
            task["schema"] = Value::from("nativetask/0")
        });
        assert!(read(&path).unwrap_err().contains("not 'nativetask/1'"));
        let path = changed("timed", |task| {
            task["simulations"].as_object_mut().unwrap().remove(TIMED);
        });
        assert!(read(&path).unwrap_err().contains("no simulation 'timed'"));
    }

    #[test]
    fn a_directory_is_every_task_below_it() {
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/data/native/tasks");
        let found = files(&[root]).unwrap();
        assert_eq!(found.len(), 2);
        assert!(found[0].ends_with("benchmark/repressilator/task.json"));
        assert!(found[1].ends_with("dosing/midazolam_repeated/task.json"));
        assert!(files(&[PathBuf::from("/no/such/task")]).is_err());
    }
}
