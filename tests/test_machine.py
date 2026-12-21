"""The machine of the speed benchmarks: its CPUs, the wait for it to be quiet, the conditions."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

from sbmlsim_compare import machine
from sbmlsim_compare import measurement as m

ROOT = Path(__file__).resolve().parents[1]


#: the releases the fixtures of `tests/data/native` are recorded at: sbmlsim,
#: sbmlsim-core and libroadrunner, the versions of the lock
#: (`test_the_fixtures_are_recorded_at_the_releases_of_the_lock`)
FIXTURE_RELEASES = ("0.87.0", "0.100.0", "2.12.0")

#: the packages of `FIXTURE_RELEASES` in its order
FIXTURE_PACKAGES = ("sbmlsim", "sbmlsim-core", "libroadrunner")


def _locked(package: str) -> str:
    """Get the version of a package of `uv.lock`, the release of the environment."""
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    return next(p["version"] for p in lock["package"] if p["name"] == package)


def test_the_fixtures_are_recorded_at_the_releases_of_the_lock() -> None:
    """A bump of the lock which does not record the fixtures again fails here.

    The fixtures of `tests/data/native` pin the portability of the native
    paths, and the tests which read them compare a fresh measurement with
    them, which holds for one build of every engine only: a move of the lock
    is therefore a dispatch of the `native-fixtures` scope of the corpora
    workflow on the releases of the new lock, and `FIXTURE_RELEASES`, which
    those pins are checked against, says which ones they are.
    """
    assert tuple(_locked(p) for p in FIXTURE_PACKAGES) == FIXTURE_RELEASES


def test_a_list_of_cpus_is_read_and_written_in_the_format_of_the_kernel() -> None:
    assert machine.parse_cpus("0-3,8,10-11") == [0, 1, 2, 3, 8, 10, 11]
    assert machine.parse_cpus("120-127\n") == list(range(120, 128))
    assert machine.format_cpus([11, 0, 1, 2, 3, 8, 10]) == "0-3,8,10-11"
    assert machine.format_cpus([5]) == "5"
    for wrong in ("", "3-1", "a"):
        with pytest.raises(ValueError):
            machine.parse_cpus(wrong)


def test_the_siblings_of_a_cpu_are_the_threads_of_its_core(tmp_path: Path) -> None:
    for cpu, listed in ((120, "120,248"), (121, "121,249")):
        topology = tmp_path / f"cpu{cpu}" / "topology"
        topology.mkdir(parents=True)
        (topology / "thread_siblings_list").write_text(listed + "\n")
    assert machine.siblings([120, 121], tmp_path) == [120, 121, 248, 249]
    # a CPU the system does not describe is itself
    assert machine.siblings([7], tmp_path) == [7]


def test_the_busy_share_is_read_from_two_readings_of_proc_stat() -> None:
    before = machine.cpu_times(
        "cpu  10 0 10 100 0 0 0 0 0 0\n"
        "cpu0 10 0 0 90 0 0 0 0 0 0\n"
        "cpu1 0 0 10 10 0 0 0 0 0 0\nintr 1 2\n"
    )
    after = machine.cpu_times(
        "cpu0 10 0 0 190 0 0 0 0 0 0\ncpu1 40 0 10 40 30 0 0 0 0 0\n"
    )
    assert before[0] == (10, 100)
    assert machine.busy_share(before, after, [0]) == 0.0
    # iowait is idle: cpu1 was busy 40 of 100 ticks
    assert machine.busy_share(before, after, [1]) == pytest.approx(40 / 100)
    assert machine.busy_share(before, after, [0, 1]) == pytest.approx(40 / 200)
    assert machine.busy_share(before, after, [5]) == 0.0


def test_the_wait_ends_when_the_machine_is_quiet_or_its_time_is_up() -> None:
    looks = iter(
        [machine.Look(0.5, 40.0), machine.Look(0.01, 50.0), machine.Look(0.01, 3.0)]
    )
    now = [0.0]

    def pause(seconds: float) -> None:
        now[0] += seconds

    logged: list[str] = []
    quiet, seen = machine.wait_quiet(
        [120],
        max_load=32,
        timeout=3600,
        look=lambda: next(looks),
        pause=pause,
        clock=lambda: now[0],
        log=logged.append,
    )
    assert quiet and len(seen) == 3
    assert "50.0% busy" in logged[0] and "load 50.0" in logged[1]
    quiet, seen = machine.wait_quiet(
        [120],
        max_load=1,
        timeout=150,
        look=lambda: machine.Look(0.9, 9.0),
        pause=pause,
        clock=lambda: now[0],
        log=logged.append,
    )
    assert not quiet and len(seen) == 4


def test_the_conditions_name_the_cpus_and_the_load(tmp_path: Path) -> None:
    out = tmp_path / "conditions.json"
    assert machine.main(["conditions", "--cpus", "0", "--out", str(out)]) == 0
    found = json.loads(out.read_text())
    assert (found["cpus"], found["quiet"], found["looks"]) == ("0", True, [])
    assert len(found["load"]) == 3
    assert "0" in found["siblings"].split(",")[0]


def test_a_measurement_records_the_cpus_of_its_process_and_the_load() -> None:
    machine_of = m.environment()["machine"]
    if hasattr(os, "sched_getaffinity"):
        assert machine.parse_cpus(machine_of["affinity"]) == sorted(
            os.sched_getaffinity(0)
        )
    assert machine_of["load"] >= 0
    document = m.measurement(
        corpus="example",
        corpus_version="1",
        model_id="decay",
        source="decay.xml",
        sha256=None,
        simulation={"kind": "timecourse"},
        engine="core",
        status=m.status(m.OK),
    )
    m.validate(document)


#: the hook of the runner of the benchmark machine
HOOK = ROOT / "scripts" / "benchmark" / "runner" / "job-started.sh"

#: the environment of a job the hook admits
ADMITTED = {
    "GITHUB_REPOSITORY": "matthiaskoenig/sbmlsim-compare",
    "GITHUB_REF": "refs/heads/develop",
    "GITHUB_WORKFLOW_REF": "matthiaskoenig/sbmlsim-compare/.github/workflows/benchmark.yml@refs/heads/develop",
    "GITHUB_EVENT_NAME": "workflow_dispatch",
}


def _hook(**changes: str) -> subprocess.CompletedProcess[str]:
    env = {"PATH": os.environ["PATH"], **ADMITTED, **changes}
    return subprocess.run(["bash", str(HOOK)], env=env, capture_output=True, text=True)


def test_the_hook_of_the_runner_admits_the_benchmark_of_develop() -> None:
    assert _hook().returncode == 0


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"GITHUB_EVENT_NAME": "pull_request"}, "the event is 'pull_request'"),
        ({"GITHUB_EVENT_NAME": "pull_request_target"}, "the event"),
        ({"GITHUB_EVENT_NAME": "schedule"}, "the event is 'schedule'"),
        ({"GITHUB_EVENT_NAME": "push"}, "the event is 'push'"),
        ({"GITHUB_REF": "refs/pull/7/merge"}, "the ref"),
        ({"GITHUB_REPOSITORY": "someone/sbmlsim-compare"}, "the repository"),
        (
            {
                "GITHUB_WORKFLOW_REF": "matthiaskoenig/sbmlsim-compare/.github/workflows/ci.yml@refs/heads/develop"
            },
            "the workflow",
        ),
        ({"GITHUB_EVENT_NAME": ""}, "the event"),
    ],
)
def test_the_hook_of_the_runner_refuses_every_other_job(
    changes: dict[str, str], reason: str
) -> None:
    refused = _hook(**changes)
    assert refused.returncode == 1
    assert reason in refused.stderr


def _workflow(name: str) -> dict:
    return yaml.safe_load(
        (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
    )


def test_the_benchmark_runs_on_the_machine_by_hand_only() -> None:
    workflow = _workflow("benchmark.yml")
    # `on` is read as True by YAML 1.1
    triggers = workflow[True]
    assert set(triggers) == {"workflow_dispatch"}
    assert workflow["permissions"] == {"contents": "read"}
    measure = workflow["jobs"]["measure"]
    assert measure["runs-on"] == "hu-gpu-benchmark"
    assert "refs/heads/develop" in measure["if"] and "pull_request" not in measure["if"]
    assert "permissions" not in measure
    assert measure["steps"][0]["with"]["persist-credentials"] is False
    publish = workflow["jobs"]["publish"]
    assert publish["runs-on"] == "ubuntu-latest"
    assert publish["permissions"] == {"contents": "write"}
    assert "--kind benchmark" in publish["steps"][-1]["run"]
    # no other workflow runs on the machine
    for other in (ROOT / ".github" / "workflows").glob("*.yml"):
        if other.name != "benchmark.yml":
            assert "hu-gpu-benchmark" not in other.read_text(encoding="utf-8"), (
                other.name
            )
            assert "self-hosted" not in other.read_text(encoding="utf-8"), other.name


def test_the_publications_of_the_results_take_turns() -> None:
    benchmark = _workflow("benchmark.yml")["jobs"]["publish"]["concurrency"]
    corpora = _workflow("corpora.yml")["jobs"]["publish"]["concurrency"]
    assert benchmark == corpora == {"group": "results", "cancel-in-progress": False}


def test_a_run_by_hand_measures_the_releases_or_the_heads_of_the_engines() -> None:
    workflow = _workflow("benchmark.yml")
    engines = workflow[True]["workflow_dispatch"]["inputs"]["engines"]
    assert engines["type"] == "choice"
    assert engines["options"] == ["release", "develop"]
    assert engines["default"] == "release"
    measure = workflow["jobs"]["measure"]
    step = next(s for s in measure["steps"] if s.get("name") == "Measure")
    assert step["env"]["BENCHMARK_ENGINES"] == "${{ inputs.engines || 'release' }}"
    publish = workflow["jobs"]["publish"]["steps"][-1]
    assert publish["env"]["CHANNEL"] == "${{ inputs.engines || 'release' }}"
    assert '--channel "$CHANNEL"' in publish["run"]
    # the input changes nothing of the job the hook admits
    assert "inputs" not in measure["if"]


def test_the_run_refuses_engines_it_does_not_know(tmp_path: Path) -> None:
    script = ROOT / "scripts" / "benchmark" / "run.sh"
    refused = subprocess.run(
        ["bash", str(script), str(tmp_path / "out")],
        env={**os.environ, "BENCHMARK_ENGINES": "nightly", "WASI_SDK_PATH": "/none"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert refused.returncode == 2
    assert "release or develop" in refused.stderr


def test_the_harnesses_of_amici_are_built_from_the_replays_before_a_wait() -> None:
    # a harness of AMICI replays the calls of the Python path, so it is built after
    # the Python path ran and before the wait which precedes the timed native paths
    lines = (
        (ROOT / "scripts" / "benchmark" / "run.sh")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    python = next(k for k, line in enumerate(lines) if "native python" in line)
    build = next(
        k
        for k, line in enumerate(lines)
        if "native amici" in line and "--build-only" in lines[k + 1]
    )
    wait = next(
        k
        for k, line in enumerate(lines)
        if "conditions-native-cpp.json" in line and "wait_quiet" in line
    )
    timed = next(
        k
        for k, line in enumerate(lines)
        if line.startswith("pinned") and "native amici" in line
    )
    assert python < build < wait < timed


def test_corpus_slots_install_a_private_service_and_restrict_the_hook(
    tmp_path: Path,
) -> None:
    for slot in (0, 7):
        root = tmp_path / str(slot)
        app = root / "actions-runner"
        app.mkdir(parents=True)
        config = app / "config.sh"
        config.touch(mode=0o755)
        subprocess.run(
            [
                "bash",
                str(HOOK.with_name("setup.sh")),
                "--corpus-slot",
                str(slot),
                str(root),
            ],
            check=True,
        )
        unit = (root / f"hu-gpu-corpora-{slot}.service").read_text()
        cpus = f"{slot * 8}-{slot * 8 + 7}"
        assert f"AllowedCPUs={cpus}\n" in unit and "MemoryMax=128G\n" in unit
        assert f'taskset -c "{cpus}"' in (root / "start.sh").read_text()
        hook = root / "job-started.sh"
        env = {
            **os.environ,
            **ADMITTED,
            "GITHUB_WORKFLOW_REF": ADMITTED["GITHUB_WORKFLOW_REF"].replace(
                "benchmark.yml", "corpora.yml"
            ),
        }
        for job, event, allowed in [
            ("corpus", "workflow_dispatch", True),
            ("native", "workflow_dispatch", True),
            ("publish", "workflow_dispatch", False),
            ("corpus", "pull_request_target", False),
        ]:
            proc = subprocess.run(
                [hook],
                env={**env, "GITHUB_JOB": job, "GITHUB_EVENT_NAME": event},
                capture_output=True,
            )
            assert (proc.returncode == 0) == allowed
        assert (
            subprocess.run(
                [hook],
                env={**os.environ, **ADMITTED, "GITHUB_JOB": "measure"},
                capture_output=True,
            ).returncode
            != 0
        )


def test_only_corpus_measurements_run_on_the_corpus_slots() -> None:
    jobs = _workflow("corpora.yml")["jobs"]
    assert {
        name for name, job in jobs.items() if job.get("runs-on") == "hu-gpu-corpora"
    } == {"corpus", "native"}
    for name in ("corpus", "native"):
        assert "github.ref == 'refs/heads/develop'" in jobs[name]["if"]
        assert "github.event_name == 'workflow_dispatch'" in jobs[name]["if"]


def test_full_refresh_and_validation_select_the_intended_jobs() -> None:
    script = HOOK.with_name("corpus-matrix.py")

    def selection(scope: str) -> list[dict]:
        return json.loads(subprocess.check_output([sys.executable, script, scope]))

    full = selection("full")
    assert len(full) == 22
    assert selection("petab-python") == [
        r for r in full if r["corpus"].startswith("petab-")
    ]
    bio = selection("biomodels-python")
    assert bio == [r for r in full if r["corpus"] == "biomodels"]
    assert {r["shard"] for r in bio if r["name"] == "amici"} == {
        f"{i}/8" for i in range(1, 9)
    }
    assert selection("native-profile") == []
    assert selection("native-fixtures") == []
    [smoke] = selection("runner-smoke")
    assert smoke["corpus"] == "complex-models"
    assert set(smoke["engines"].split()) == {
        "core",
        "roadrunner",
        "copasi",
        "amici",
        "opencor",
    }
    jobs = _workflow("corpora.yml")["jobs"]
    for job in ("publish", "shards"):
        assert "inputs.scope != 'runner-smoke'" in jobs[job]["if"]
    assert "needs.publish.result == 'success'" in jobs["pages"]["if"]
    for job in ("corpus", "shards", "publish"):
        assert "inputs.scope != 'native-profile'" in jobs[job]["if"]
        assert "inputs.scope != 'native-fixtures'" in jobs[job]["if"]
    assert jobs["native"]["runs-on"] == "hu-gpu-corpora"
    assert (
        """'native-profile' && '["biomodels"]'"""
        in jobs["native"]["strategy"]["matrix"]["corpus"]
    )
    steps = {step["name"]: step for step in jobs["native"]["steps"] if "name" in step}
    for name in (
        "Run the native benchmark",
        "Check that the paths agree",
        "Upload the measurements",
    ):
        assert "inputs.scope != 'native-profile'" in steps[name]["if"]
        assert "inputs.scope != 'native-fixtures'" in steps[name]["if"]
    fixtures = steps["Generate the two release fixtures"]
    assert fixtures["if"] == "${{ inputs.scope == 'native-fixtures' }}"
    # the fixtures are recorded at `FIXTURE_RELEASES`, the profile at the
    # reviewed revision of its archived tasks
    checkout = jobs["native"]["steps"][0]
    assert checkout["with"]["ref"] == (
        "${{ inputs.scope == 'native-profile' && "
        "'eb5bb97891ae243839ebfe9a090fa17988f5483e' || github.sha }}"
    )
    profile = steps["Install the archived native profile"]
    assert profile["if"] == "${{ inputs.scope == 'native-profile' }}"
    assert profile["run"] == "uv sync --frozen --extra dev"
    install = steps["Install the matched release fixtures"]
    assert install["if"] == fixtures["if"]
    for package, version in zip(FIXTURE_PACKAGES, FIXTURE_RELEASES, strict=True):
        assert f'"{package}=={version}"' in install["run"]
    assert '"libopencor==2.20261211.0" "sbml2cellml==0.7.3"' in install["run"]
    sbmlsim, core, _ = FIXTURE_RELEASES
    assert f"('{sbmlsim}', '{core}')" in fixtures["run"]
    assert "fixture_provenance.py fixtures" in fixtures["run"]
    assert "--models repressilator" in fixtures["run"]
    assert "--models midazolam_repeated" in fixtures["run"]
    assert "--paths python rust cpp --engines core roadrunner" in fixtures["run"]
    # the python path measures every engine of the environment, and the fixture
    # set is the official comparisons (`tests/native/test_check.py`), so
    # the step keeps the engines it checked and nothing else
    assert "FIXTURE_ENGINES" in fixtures["run"]
    assert (
        steps["Upload the checked native fixtures"]["with"]["name"]
        == "native-release-fixtures"
    )


def test_source_resolver_rejects_an_arbitrary_ref_before_git_or_http(
    tmp_path: Path,
) -> None:
    p = HOOK.with_name("resolve-source.sh")
    for ref in ("feature", "refs/pull/42/head", "main:other", "0.69.7^{}"):
        result = subprocess.run(["bash", p, ref], capture_output=True, text=True)
        assert result.returncode != 0 and "Unsupported sbmlsim ref" in result.stderr

    # Redirect the upstream Git URL to a local repository to exercise the real ref lookup.
    repo = tmp_path / "source"
    subprocess.run(["git", "init", "-q", "-b", "main", repo], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            repo,
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@invalid",
            "commit",
            "-qm",
            "initial",
            "--allow-empty",
        ],
        check=True,
    )
    env = {
        **os.environ,
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": f"url.{repo}.insteadOf",
        "GIT_CONFIG_VALUE_0": "https://github.com/matthiaskoenig/sbmlsim",
    }
    assert subprocess.check_output(
        ["bash", p, "main"], env=env
    ) == subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"])

    # Exercise the actual release runner, stopping at dependency installation.
    git = [
        "git",
        "-C",
        str(repo),
        "-c",
        "user.name=test",
        "-c",
        "user.email=test@invalid",
    ]
    subprocess.run([*git, "tag", "-a", "0.70.0", "-m", "release"], check=True)
    curl = tmp_path / "curl"
    curl.write_text("""#!/bin/sh
echo '{"tag_name":"0.70.0","draft":false,"prerelease":false}'
""")
    uv = tmp_path / "uv"
    uv.write_text('#!/bin/sh\necho "$@"\nexit 76\n')
    for exe in (curl, uv):
        exe.chmod(0o755)
    result = subprocess.run(
        ["bash", ROOT / "scripts/benchmark/run.sh", tmp_path / "out"],
        env={
            **env,
            "PATH": f"{tmp_path}:{env['PATH']}",
            "SBMLSIM_BRANCH": "0.70.0",
            "BENCHMARK_CACHE": str(tmp_path / "cache"),
        },
        capture_output=True,
        text=True,
    )
    sha = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    assert result.returncode == 76, result.stderr
    assert (
        f"sbmlsim @ git+https://github.com/matthiaskoenig/sbmlsim@{sha}"
        in result.stdout
    )


def test_fixture_provenance_checks_complete_pairs_and_records_both_locks(
    tmp_path: Path,
) -> None:
    lock = tmp_path / "native/rust/Cargo.lock"
    lock.parent.mkdir(parents=True)
    lock.write_bytes(b"input Rust")
    (tmp_path / "uv.lock").write_bytes(b"input Python")
    subprocess.run(["git", "init", "-q", tmp_path], check=True)
    git = ["git", "-C", str(tmp_path)]
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run(
        [
            *git,
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@invalid",
            "commit",
            "-qm",
            "locks",
        ],
        check=True,
    )
    sha = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    lock.write_bytes(b"resolved Rust")
    shutil.copyfile(ROOT / "tests/data/native/check.json", tmp_path / "check.json")
    env = {
        **os.environ,
        "GITHUB_SHA": sha,
        "GITHUB_RUN_ID": "12",
        "GITHUB_RUN_ATTEMPT": "2",
        "RUNNER_NAME": "hu-gpu-corpora-3",
    }
    measurement = tmp_path / "measurements/benchmark/core/rust/model.json"
    measurement.parent.mkdir(parents=True)
    measurement.write_text(
        '{"environment":{"native_model":{"library_path":"/local/build/model.so"}},"value":1e-5}'
    )
    cmd = [sys.executable, ROOT / "scripts/benchmark/fixture_provenance.py", tmp_path]
    subprocess.run(cmd, check=True, cwd=tmp_path, env=env)
    assert measurement.read_text() == (
        '{"environment":{"native_model":{"library_path":"model.so"}},"value":1e-5}'
    )
    provenance = json.loads((tmp_path / "provenance.json").read_text())
    assert provenance["PRODUCER_SHA"] == sha
    assert (
        provenance["input_locks"]["native/rust/Cargo.lock"]
        == hashlib.sha256(b"input Rust").hexdigest()
    )
    assert (
        provenance["locks"]["native/rust/Cargo.lock"]
        == hashlib.sha256(b"resolved Rust").hexdigest()
    )
    check = json.loads((tmp_path / "check.json").read_text())
    check["rows"] = [r for r in check["rows"] if r["path"] != "cpp"]
    (tmp_path / "check.json").write_text(json.dumps(check))
    failed = subprocess.run(cmd, cwd=tmp_path, env=env, capture_output=True, text=True)
    assert failed.returncode and "matched native fixture" in failed.stderr


def test_petab_refresh_refuses_incomplete_or_replaced_base() -> None:
    import runpy

    module = runpy.run_path(str(HOOK.with_name("check-petab-base.py")))
    check = module["check"]
    run = {
        "id": module["BASE_RUN"],
        "head_sha": module["BASE_SHA"],
        "head_branch": "develop",
        "event": "workflow_dispatch",
        "path": ".github/workflows/corpora.yml",
        "status": "completed",
        "conclusion": "failure",
        "run_attempt": 1,
        "head_repository": {"full_name": module["BASE_REPOSITORY"]},
    }
    jobs: list[dict] = [
        {"name": name, "conclusion": "success"} for name in ("fetch", "publish")
    ]
    for name, step in module["DIFFERENCES"].items():
        jobs.append(
            {
                "name": name,
                "conclusion": "failure",
                "steps": [
                    {"name": step, "conclusion": "failure"},
                    {"name": "Run the corpus", "conclusion": "success"},
                    {"name": "Upload the measurements", "conclusion": "success"},
                ],
            }
        )
    full = json.loads(
        subprocess.check_output(
            [sys.executable, HOOK.with_name("corpus-matrix.py"), "full"]
        )
    )
    names = ["corpora-inputs"] + [
        f"measurements-{row['corpus']}-{row['name'].replace(' ', '-')}"
        + (f"-{row['part']}" if "part" in row else "")
        for row in full
    ]
    names += [
        f"measurements-native-{corpus}"
        for corpus in ("benchmark", "dosing", "complex-models", "biomodels")
    ]
    artifacts = [
        {
            "name": name,
            "size_in_bytes": 1,
            "expired": False,
            "digest": "sha256:" + module["REVIEWED_DIGESTS"].get(name, "f" * 64),
        }
        for name in names
    ]
    check(run, jobs, artifacts)
    with pytest.raises(ValueError, match="Unrecognized"):
        check({**run, "head_sha": "0" * 40}, jobs, artifacts)
    with pytest.raises(ValueError, match="publication"):
        check(run, jobs[1:], artifacts)
    with pytest.raises(ValueError, match="Missing immutable"):
        check(run, jobs, artifacts[:-1])
    with pytest.raises(ValueError, match="replaced"):
        check(
            run,
            jobs,
            [{**artifacts[0], "digest": "sha256:" + "0" * 64}, *artifacts[1:]],
        )
    with pytest.raises(ValueError, match="Incomplete"):
        check(
            run,
            [*jobs, {"name": "native (biomodels)", "conclusion": "timed_out"}],
            artifacts,
        )
    jobs[-2]["steps"][-1]["conclusion"] = "failure"
    with pytest.raises(ValueError, match="Missing complete"):
        check(run, jobs, artifacts)


def test_fixture_provenance_records_a_producer_which_is_no_workflow(
    tmp_path: Path,
) -> None:
    # a run on a cluster records the fixtures from a copy of the source which
    # carries no `.git` and runs in no workflow: it names the commit it was
    # copied from, the repository that commit lives in, and its own run
    source = tmp_path / "source"
    lock = source / "native/rust/Cargo.lock"
    lock.parent.mkdir(parents=True)
    lock.write_bytes(b"input Rust")
    (source / "uv.lock").write_bytes(b"input Python")
    subprocess.run(["git", "init", "-q", source], check=True)
    git = ["git", "-C", str(source)]
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run(
        [
            *git,
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@invalid",
            "commit",
            "-qm",
            "locks",
        ],
        check=True,
    )
    sha = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()

    copy = tmp_path / "checkout"  # no .git, as the bootstrap of a run writes it
    shutil.copytree(source, copy, ignore=shutil.ignore_patterns(".git"))
    (copy / "native/rust/Cargo.lock").write_bytes(b"resolved Rust")
    shutil.copyfile(ROOT / "tests/data/native/check.json", copy / "check.json")
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("GITHUB_", "RUNNER_"))
    }
    subprocess.run(
        [sys.executable, ROOT / "scripts/benchmark/fixture_provenance.py", copy],
        check=True,
        cwd=copy,
        env={
            **environment,
            "FIXTURE_PRODUCER_SHA": sha,
            "FIXTURE_SOURCE": str(source),
            "FIXTURE_RUN": "the run 20261208T071025Z-full of the site hu-hpc",
        },
    )
    provenance = json.loads((copy / "provenance.json").read_text())
    assert provenance["PRODUCER_SHA"] == sha
    assert (
        provenance["FIXTURE_RUN"] == "the run 20261208T071025Z-full of the site hu-hpc"
    )
    assert "GITHUB_SHA" not in provenance
    assert (
        provenance["input_locks"]["native/rust/Cargo.lock"]
        == hashlib.sha256(b"input Rust").hexdigest()
    )
    assert (
        provenance["locks"]["native/rust/Cargo.lock"]
        == hashlib.sha256(b"resolved Rust").hexdigest()
    )


def test_the_load_is_the_cpus_the_machine_keeps_busy() -> None:
    # hpc-cms01-018 held a load average of 136 for six hours with every CPU
    # idle (tasks which wait on the file system); the load of the quiet
    # machine is the CPUs it keeps busy, which those tasks do not
    before = {0: (0, 0), 1: (0, 0), 2: (0, 0), 3: (0, 0)}
    after = {0: (100, 100), 1: (50, 100), 2: (0, 100), 3: (0, 100)}
    assert machine.busy_cpus(before, after) == pytest.approx(1.5)
    idle = dict.fromkeys(before, (0, 100))
    assert machine.busy_cpus(before, idle) == 0.0
    # a CPU which went offline between the readings is not counted
    assert machine.busy_cpus(before, {0: (100, 100)}) == pytest.approx(1.0)


def test_a_look_measures_the_pinned_cpus_and_the_load_over_one_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    readings = iter(
        [
            {0: (0, 0), 1: (0, 0), 2: (0, 0)},
            {0: (2, 100), 1: (100, 100), 2: (100, 100)},
        ]
    )
    monkeypatch.setattr(machine, "_read_stat", lambda: next(readings))
    monkeypatch.setattr(machine.time, "sleep", lambda seconds: None)
    look = machine.measure([0], 30.0)
    assert look.busy == pytest.approx(0.02)
    assert look.load == pytest.approx(2.02)
