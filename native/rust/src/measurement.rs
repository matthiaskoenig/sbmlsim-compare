//! The measurement JSON `measurement/1` of the Rust path, the document every path of
//! sbmlsim-compare writes (`src/sbmlsim_compare/resources/measurement-1.schema.json`).

use std::fs;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use serde_json::{Map, Value, json};

use crate::task::Task;

/// The version of the document.
pub const SCHEMA_VERSION: &str = "measurement/1";

/// The engine of the Rust path.
pub const ENGINE: &str = "core";

/// The path.
pub const PATH: &str = "rust";

/// The model backend of sbmlsim-core a measurement ran (`engine.model_backend`).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Backend {
    /// The native C model, compiled by the C compiler of the machine.
    NativeC,
    /// The JIT, which compiles the functions of the C model in the process.
    NativeJit,
}

impl Backend {
    /// The name of the backend in a measurement.
    pub fn name(self) -> &'static str {
        match self {
            Backend::NativeC => "native-c",
            Backend::NativeJit => "native-jit",
        }
    }

    /// The row of a measurement of the backend and the directory of its file, its path
    /// followed by `-jit` for the JIT, as `sbmlsim_compare.measurement.row_path` names it.
    pub fn row(self) -> &'static str {
        match self {
            Backend::NativeC => PATH,
            Backend::NativeJit => "rust-jit",
        }
    }
}

/// The status of a measurement: `ok`, `unsupported` or `failed` with its message.
#[derive(Debug, Clone, PartialEq)]
pub enum Status {
    Ok,
    Unsupported(String),
    Failed(String),
}

impl Status {
    fn to_json(&self) -> Value {
        match self {
            Status::Ok => json!({"code": "ok", "message": null, "outcome": "ok"}),
            Status::Unsupported(message) => {
                json!({"code": "unsupported", "message": message, "outcome": "unsupported"})
            }
            Status::Failed(message) => {
                json!({"code": "failed", "message": message, "outcome": "error"})
            }
        }
    }
}

/// The timing of a phase: the median of its rounds and the rounds, in seconds.
#[derive(Debug, Clone, PartialEq)]
pub struct Timing {
    pub rounds: Vec<f64>,
    pub calls: usize,
    pub warmups: usize,
}

impl Timing {
    fn to_json(&self) -> Value {
        json!({
            "median": median(&self.rounds),
            "rounds": self.rounds,
            "calls": self.calls,
            "warmups": self.warmups,
        })
    }
}

/// The output of a simulation: its columns and its rows.
#[derive(Debug, Clone, PartialEq)]
pub struct Output {
    pub columns: Vec<String>,
    pub n_rows: usize,
    /// `n_rows * columns.len()` values, row major.
    pub values: Vec<f64>,
}

impl Output {
    fn to_json(&self) -> Value {
        let width = self.columns.len();
        let rows: Vec<Value> = (0..self.n_rows)
            .map(|row| {
                Value::Array(
                    self.values[row * width..(row + 1) * width]
                        .iter()
                        .map(|v| number(*v))
                        .collect(),
                )
            })
            .collect();
        json!({"columns": self.columns, "values": rows})
    }
}

/// A value as the measurement writes it: the shortest decimal which reads back as the double
/// (serde_json with `float_roundtrip`), a value which is not finite by its name.
pub fn number(value: f64) -> Value {
    if value.is_nan() {
        Value::from("NaN")
    } else if value == f64::INFINITY {
        Value::from("Infinity")
    } else if value == f64::NEG_INFINITY {
        Value::from("-Infinity")
    } else {
        json!(value)
    }
}

/// The median of values, the mean of the two middle ones of an even number.
pub fn median(values: &[f64]) -> f64 {
    let mut sorted = values.to_vec();
    sorted.sort_by(f64::total_cmp);
    let n = sorted.len();
    if n == 0 {
        return f64::NAN;
    }
    if n % 2 == 1 {
        sorted[n / 2]
    } else {
        (sorted[n / 2 - 1] + sorted[n / 2]) / 2.0
    }
}

/// Where sbmlsim-core and this binary were built from, embedded by `build.rs`.
#[derive(Debug, Clone)]
pub struct Provenance {
    /// The version of the crates of sbmlsim-core.
    pub core_version: String,
    /// The repository of the crates.
    pub core_url: String,
    /// The tag or branch the build asked for.
    pub core_revision: String,
    /// The commit cargo locked.
    pub core_commit: String,
    /// The version of this binary.
    pub version: String,
    /// The commit of sbmlsim-compare the binary was built from, empty outside a checkout.
    pub commit: String,
    /// Whether the checkout had changes when the binary was built.
    pub dirty: bool,
}

impl Provenance {
    /// The provenance of this build.
    pub fn of_build() -> Provenance {
        Provenance {
            core_version: env!("SBMLSIM_CORE_VERSION").to_string(),
            core_url: env!("SBMLSIM_CORE_URL").to_string(),
            core_revision: env!("SBMLSIM_CORE_REVISION").to_string(),
            core_commit: env!("SBMLSIM_CORE_COMMIT").to_string(),
            version: env!("CARGO_PKG_VERSION").to_string(),
            commit: env!("SBMLSIM_COMPARE_COMMIT").to_string(),
            dirty: env!("SBMLSIM_COMPARE_DIRTY") == "true",
        }
    }

    /// The version of the engine as a measurement names it, the version of the crates with
    /// their commit, e.g. `0.51.1 (git 5ddd0c6d)`.
    pub fn engine_version(&self) -> String {
        let commit: String = self.core_commit.chars().take(8).collect();
        format!("{} (git {commit})", self.core_version)
    }

    fn environment(&self) -> Value {
        let mut sources = Map::new();
        sources.insert(
            "sbmlsim-core".to_string(),
            json!({
                "kind": "vcs",
                "url": self.core_url,
                "vcs": "git",
                "commit": self.core_commit,
                "requested_revision": self.core_revision,
            }),
        );
        if !self.commit.is_empty() {
            sources.insert(
                "sbmlsim-compare-native".to_string(),
                json!({"kind": "directory", "editable": false, "commit": self.commit, "dirty": self.dirty}),
            );
        }
        json!({
            "python": null,
            "machine": machine(),
            "rust": rust(),
            "packages": {
                "sbmlsim-core": self.core_version,
                "sbmlsim-compare-native": self.version,
            },
            "sources": sources,
        })
    }
}

/// The Rust toolchain and the profile the binary was built with (`build.rs`).
fn rust() -> Value {
    let or_null = |value: &str| {
        if value.is_empty() {
            Value::Null
        } else {
            Value::from(value)
        }
    };
    json!({
        "rustc": env!("SBMLSIM_COMPARE_RUSTC"),
        "llvm": or_null(env!("SBMLSIM_COMPARE_LLVM")),
        "host": or_null(env!("SBMLSIM_COMPARE_HOST")),
        "profile": or_null(env!("SBMLSIM_COMPARE_PROFILE")),
    })
}

/// The physical memory of the machine in bytes (`MemTotal` of `/proc/meminfo`), `None` without it.
fn memory() -> Option<u64> {
    let text = fs::read_to_string("/proc/meminfo").ok()?;
    let line = text.lines().find(|line| line.starts_with("MemTotal:"))?;
    let kib: u64 = line.split_whitespace().nth(1)?.parse().ok()?;
    Some(kib * 1024)
}

/// The name of the operating system (`PRETTY_NAME` of os-release), `None` without it.
fn operating_system() -> Option<String> {
    let text = fs::read_to_string("/etc/os-release")
        .or_else(|_| fs::read_to_string("/usr/lib/os-release"))
        .ok()?;
    let value = text
        .lines()
        .find_map(|line| line.strip_prefix("PRETTY_NAME="))?;
    Some(value.trim().trim_matches('"').to_string())
}

/// The machine the binary runs on.
fn machine() -> Value {
    let system = match std::env::consts::OS {
        "linux" => "Linux",
        "macos" => "Darwin",
        "windows" => "Windows",
        other => other,
    };
    let release = fs::read_to_string("/proc/sys/kernel/osrelease")
        .map(|text| text.trim().to_string())
        .unwrap_or_default();
    let cpus = std::thread::available_parallelism().map_or(1, |n| n.get());
    let libc = if cfg!(target_env = "gnu") {
        Value::from("glibc")
    } else if cfg!(target_env = "musl") {
        Value::from("musl")
    } else {
        Value::Null
    };
    json!({
        "system": system,
        "release": release,
        "architecture": std::env::consts::ARCH,
        "processor": std::env::consts::ARCH,
        "cpus": cpus,
        "libc": libc,
        "cpu": cpu_of_cpuinfo(&fs::read_to_string("/proc/cpuinfo").unwrap_or_default()),
        "memory": memory(),
        "os": operating_system(),
    })
}

/// The vector extensions of a CPU a measurement records, `CPU_FEATURES` of
/// `sbmlsim_compare.measurement`.
const CPU_FEATURES: [&str; 12] = [
    "sse4_2",
    "avx",
    "avx2",
    "fma",
    "avx512f",
    "avx512dq",
    "avx512bw",
    "avx512vl",
    "avx512_vnni",
    "avx512_bf16",
    "avx512_fp16",
    "amx_tile",
];

/// The CPU of the text of `/proc/cpuinfo`: the vendor, the model name and the
/// features of `CPU_FEATURES` of its first processor, as the Python path
/// records it.
fn cpu_of_cpuinfo(text: &str) -> Value {
    let mut fields: Map<String, Value> = Map::new();
    for line in text.lines() {
        if line.trim().is_empty() {
            if !fields.is_empty() {
                break;
            }
            continue;
        }
        if let Some((key, value)) = line.split_once(':') {
            fields
                .entry(key.trim().to_string())
                .or_insert_with(|| Value::from(value.trim()));
        }
    }
    let text_of = |key: &str| match fields.get(key).and_then(Value::as_str) {
        Some(value) if !value.is_empty() => Value::from(value),
        _ => Value::Null,
    };
    let flags: Vec<&str> = fields
        .get("flags")
        .and_then(Value::as_str)
        .unwrap_or_default()
        .split_whitespace()
        .collect();
    let features: Vec<&str> = CPU_FEATURES
        .iter()
        .copied()
        .filter(|feature| flags.contains(feature))
        .collect();
    json!({
        "vendor": text_of("vendor_id"),
        "model": text_of("model name"),
        "features": features,
    })
}

/// The time as ISO 8601 in UTC, to the second.
pub fn now() -> String {
    let seconds = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |d| d.as_secs());
    iso8601(seconds)
}

/// The ISO 8601 date and time of seconds since the epoch, in UTC.
pub fn iso8601(seconds: u64) -> String {
    let days = (seconds / 86_400) as i64;
    let rest = seconds % 86_400;
    // the civil date of a day count, Howard Hinnant's `civil_from_days`
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = yoe + era * 400 + i64::from(month <= 2);
    format!(
        "{year:04}-{month:02}-{day:02}T{:02}:{:02}:{:02}+00:00",
        rest / 3600,
        rest % 3600 / 60,
        rest % 60
    )
}

/// What was measured of a task.
#[derive(Debug, Clone)]
pub struct Measured {
    pub backend: Backend,
    pub status: Status,
    /// The phases by name, in their order.
    pub timings: Vec<(String, Timing)>,
    /// The outputs by the names of the simulations.
    pub outputs: Vec<(String, Output)>,
    pub native_model: Option<Value>,
    pub core_stats: Map<String, Value>,
}

impl Measured {
    /// Nothing measured yet of a task on a backend.
    pub fn new(backend: Backend) -> Measured {
        Measured {
            backend,
            status: Status::Ok,
            timings: Vec::new(),
            outputs: Vec::new(),
            native_model: None,
            core_stats: Default::default(),
        }
    }
}

/// The measurement of a task.
pub fn document(task: &Task, measured: &Measured, provenance: &Provenance) -> Value {
    let mut model = json!({
        "id": task.model.id,
        "source": task.model.source,
        "sha256": task.model.sha256,
    });
    if !task.model.tags.is_empty() {
        let mut tags = task.model.tags.clone();
        tags.sort();
        model["tags"] = json!(tags);
    }
    let timings: Map<String, Value> = measured
        .timings
        .iter()
        .map(|(name, timing)| (name.clone(), timing.to_json()))
        .collect();
    let outputs: Map<String, Value> = measured
        .outputs
        .iter()
        .map(|(name, output)| (name.clone(), output.to_json()))
        .collect();
    let values = json!({
        "repetitions": task.measure.repetitions,
        "warmups": task.measure.warmups,
        "rounds": task.measure.rounds,
    });
    let mut environment = provenance.environment();
    if let Some(model) = &measured.native_model {
        environment["native_model"] = model.clone();
    }
    let mut simulation = task.simulation.clone();
    simulation["core_stats"] = json!(measured.core_stats);
    json!({
        "schema": SCHEMA_VERSION,
        "created": now(),
        "corpus": {"name": task.corpus.name, "version": task.corpus.version},
        "model": model,
        "simulation": simulation,
        "engine": {"name": ENGINE, "version": provenance.engine_version(), "integrator_backend": "native", "model_backend": measured.backend.name()},
        "path": PATH,
        "status": measured.status.to_json(),
        "timings": timings,
        "agreement": {"core": null, "reference": null},
        "values": values,
        "task": {"file": task.file, "sha256": task.sha256},
        "outputs": outputs,
        "environment": environment,
    })
}

/// The file of a measurement in a directory, `<corpus>/<engine>/<row>/<model id>.json` with
/// the row of its backend (`rust`, `rust-jit`), a `/` of the model id a directory, as
/// `sbmlsim_compare.measurement.file_of` names it.
pub fn file_of(task: &Task, backend: Backend, out: &Path) -> PathBuf {
    let parts: Vec<&str> = task
        .model
        .id
        .split('/')
        .filter(|p| !p.is_empty() && *p != "." && *p != "..")
        .collect();
    let mut path = out.join(&task.corpus.name).join(ENGINE).join(backend.row());
    for part in &parts[..parts.len().saturating_sub(1)] {
        path = path.join(part);
    }
    path.join(format!("{}.json", parts.last().copied().unwrap_or("model")))
}

/// Writes a measurement into a directory, through a temporary file which replaces it.
pub fn write(
    document: &Value,
    task: &Task,
    backend: Backend,
    out: &Path,
) -> Result<PathBuf, String> {
    let path = file_of(task, backend, out);
    let parent = path.parent().expect("a measurement has a directory");
    fs::create_dir_all(parent).map_err(|e| format!("{}: {e}", parent.display()))?;
    let name = path.file_name().unwrap().to_string_lossy();
    let temporary = parent.join(format!(".{name}.tmp"));
    let text = serde_json::to_string_pretty(document).map_err(|e| e.to_string())? + "\n";
    fs::write(&temporary, text).map_err(|e| format!("{}: {e}", temporary.display()))?;
    fs::rename(&temporary, &path).map_err(|e| format!("{}: {e}", path.display()))?;
    Ok(path)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_value_which_is_not_finite_is_written_by_its_name() {
        assert_eq!(number(f64::NAN), Value::from("NaN"));
        assert_eq!(number(f64::INFINITY), Value::from("Infinity"));
        assert_eq!(number(f64::NEG_INFINITY), Value::from("-Infinity"));
        // the shortest decimal which reads back as the double
        let value = 0.1 + 0.2;
        let text = serde_json::to_string(&number(value)).unwrap();
        assert_eq!(text, "0.30000000000000004");
        let back: f64 = serde_json::from_str(&text).unwrap();
        assert_eq!(back.to_bits(), value.to_bits());
    }

    #[test]
    fn the_median_of_an_even_number_is_the_mean_of_the_middle_ones() {
        assert_eq!(median(&[3.0, 1.0, 2.0]), 2.0);
        assert_eq!(median(&[4.0, 1.0, 2.0, 3.0]), 2.5);
        assert!(median(&[]).is_nan());
    }

    #[test]
    fn the_cpu_is_read_from_cpuinfo() {
        let text = "processor\t: 0\nvendor_id\t: GenuineIntel\n\
            model name\t: Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz\n\
            flags\t\t: fpu sse4_2 avx avx2 fma avx512f avx512bw\n\n\
            processor\t: 1\nvendor_id\t: other\n";
        assert_eq!(
            cpu_of_cpuinfo(text),
            json!({
                "vendor": "GenuineIntel",
                "model": "Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz",
                "features": ["sse4_2", "avx", "avx2", "fma", "avx512f", "avx512bw"],
            })
        );
        assert_eq!(
            cpu_of_cpuinfo(""),
            json!({"vendor": null, "model": null, "features": []})
        );
    }

    #[test]
    fn the_time_is_iso_8601_in_utc() {
        assert_eq!(iso8601(0), "1970-01-01T00:00:00+00:00");
        assert_eq!(iso8601(951_782_400), "2000-02-29T00:00:00+00:00");
        assert_eq!(iso8601(1_796_083_199), "2026-11-30T23:59:59+00:00");
    }
}
