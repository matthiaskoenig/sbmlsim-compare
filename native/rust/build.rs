//! Embeds where the binary was built from, which every measurement records: the version, the
//! repository, the requested tag or branch and the locked commit of the crates of sbmlsim-core
//! (from `Cargo.lock`), the commit of sbmlsim-compare and whether its checkout had changes, and the
//! Rust toolchain and the profile of the build.

use std::path::Path;
use std::process::Command;

fn main() {
    let manifest = std::env::var("CARGO_MANIFEST_DIR").expect("cargo sets CARGO_MANIFEST_DIR");
    let manifest = Path::new(&manifest);
    let lock = manifest.join("Cargo.lock");
    println!("cargo:rerun-if-changed={}", lock.display());
    let text = std::fs::read_to_string(&lock).unwrap_or_default();
    let (version, source) = locked(&text, "sbmlsim-engine").unwrap_or_default();
    // `git+<url>?tag=<tag>#<commit>` or `?branch=` or `?rev=`
    let source = source.strip_prefix("git+").unwrap_or(&source);
    let (location, commit) = source.split_once('#').unwrap_or((source, ""));
    let (url, query) = location.split_once('?').unwrap_or((location, ""));
    let revision = query.split_once('=').map_or("", |(_, value)| value);
    println!("cargo:rustc-env=SBMLSIM_CORE_VERSION={version}");
    println!("cargo:rustc-env=SBMLSIM_CORE_URL={url}");
    println!("cargo:rustc-env=SBMLSIM_CORE_REVISION={revision}");
    println!("cargo:rustc-env=SBMLSIM_CORE_COMMIT={commit}");

    let commit = git(manifest, &["rev-parse", "HEAD"]).unwrap_or_default();
    let dirty = git(manifest, &["status", "--porcelain", "--untracked-files=no"])
        .is_some_and(|changes| !changes.is_empty());
    println!("cargo:rustc-env=SBMLSIM_COMPARE_COMMIT={commit}");
    println!("cargo:rustc-env=SBMLSIM_COMPARE_DIRTY={dirty}");
    // the toolchain which builds the binary: `rustc -vV` of the compiler cargo runs, its version
    // with its commit, its LLVM and its host, and the profile of the build (`release`, `debug`)
    let rustc = std::env::var("RUSTC").unwrap_or_else(|_| "rustc".to_string());
    let verbose = Command::new(&rustc)
        .arg("-vV")
        .output()
        .ok()
        .filter(|output| output.status.success())
        .map(|output| String::from_utf8_lossy(&output.stdout).to_string())
        .unwrap_or_default();
    let field = |name: &str| {
        verbose
            .lines()
            .find_map(|line| line.strip_prefix(&format!("{name}: ")))
            .unwrap_or_default()
            .trim()
            .to_string()
    };
    let version = verbose
        .lines()
        .next()
        .unwrap_or_default()
        .trim()
        .to_string();
    println!("cargo:rustc-env=SBMLSIM_COMPARE_RUSTC={version}");
    println!(
        "cargo:rustc-env=SBMLSIM_COMPARE_LLVM={}",
        field("LLVM version")
    );
    println!("cargo:rustc-env=SBMLSIM_COMPARE_HOST={}", field("host"));
    println!(
        "cargo:rustc-env=SBMLSIM_COMPARE_PROFILE={}",
        std::env::var("PROFILE").unwrap_or_default()
    );

    // a new commit or a change of the index builds the provenance again
    for name in ["HEAD", "index"] {
        if let Some(path) = git(manifest, &["rev-parse", "--git-path", name]) {
            let path = manifest.join(path);
            println!("cargo:rerun-if-changed={}", path.display());
        }
    }
}

/// The version and the source of a package of a lock file.
fn locked(lock: &str, name: &str) -> Option<(String, String)> {
    let mut version = None;
    let mut found = false;
    for line in lock.lines() {
        if line == "[[package]]" {
            found = false;
            version = None;
        } else if line == format!("name = \"{name}\"") {
            found = true;
        } else if let Some(value) = line.strip_prefix("version = ") {
            version = Some(value.trim_matches('"').to_string());
        } else if let Some(value) = line.strip_prefix("source = ")
            && found
        {
            return Some((
                version.unwrap_or_default(),
                value.trim_matches('"').to_string(),
            ));
        }
    }
    None
}

/// The output of a command of git in a directory, `None` when it fails.
fn git(directory: &Path, arguments: &[&str]) -> Option<String> {
    let output = Command::new("git")
        .arg("-C")
        .arg(directory)
        .args(arguments)
        .output()
        .ok()?;
    output
        .status
        .success()
        .then(|| String::from_utf8_lossy(&output.stdout).trim().to_string())
}
