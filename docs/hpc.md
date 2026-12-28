# Runs on an HPC cluster

A complete run of sbmlsim-compare is 22 measurements of the corpora and one speed benchmark per engine channel. The workflows in `.github/workflows/` run them on the self-hosted runners of one machine; `scripts/slurm/` runs the same work on any cluster with slurm, from one command, with every value which belongs to a cluster in a profile and every value which belongs to a measurement in the package.

## One plan, two executors

`sbmlsim_compare.plan` holds the work units of a run. A unit is a corpus, an engine group, an optional shard of it, and the hints of what it needs: `python -m sbmlsim_compare plan full` prints them as a table, `--format github` as the matrix of the trusted dispatch of `corpora.yml`, `--format slurm` as the lines a job array reads. `scripts/benchmark/runner/corpus-matrix.py` is a wrapper of that module, so the matrix of the workflow and the tasks of the array are two readings of one list and cannot drift apart.

Two settings of a unit are measurement relevant and live only there: `WORKERS` (4) and `TIMEOUT` (1800 s). `WORKERS` is the number of processes the models of a corpus run in, each model in one process. A timing is comparable only against one measured with the same number of processes beside it, so no profile, variable or flag of the harness changes them, and `site.sh` refuses a profile which tries to.

```bash
python -m sbmlsim_compare plan full                      # the units of a complete run
python -m sbmlsim_compare plan full --format slurm       # as a job array reads them
python -m sbmlsim_compare plan full --shards biomodels:amici=4
```

## The site profile

A site is a file of `KEY=value` in `scripts/slurm/sites/`. `sites/default.env` carries the defaults and is the list of the keys a profile may set: `site.sh` sources it, then the profile, and ends the harness naming any key the defaults do not document, so a typo is never silently ignored. A key which the caller already set in the environment wins over both, as the override of one submission.

| Key | What it is |
|---|---|
| `SITE_NAME` | the name of the site, which the note of a published run carries |
| `SITE_PARTITION_CORPORA`, `SITE_PARTITION_BENCHMARK` | the partitions of the two kinds of job |
| `SITE_ACCOUNT`, `SITE_QOS` | the account and the QOS of a job, empty for the default of the site |
| `SITE_RUN_ROOT` | the root of a run, a template which may name `$USER` or `$HOME` |
| `SITE_CPUS_PER_UNIT`, `SITE_MEMORY_PER_UNIT` | the CPUs and gigabytes of a corpus task |
| `SITE_HOURS_SCALE` | the hints of the plan times this, for a slower or a faster site |
| `SITE_BENCHMARK_WHOLE_NODE` | ask for every CPU and nearly all the memory of one node, which `OverSubscribe=NO` makes de facto exclusive |
| `SITE_BENCHMARK_NODE_CPUS`, `SITE_BENCHMARK_NODE_MEMORY` | the size of that node |
| `SITE_BENCHMARK_EXCLUSIVE` | add `--exclusive`, for a site which permits it |
| `SITE_BENCHMARK_HOURS` | the hours the benchmark job is given, 20 for the roughly twelve a complete benchmark of a node of hu-hpc takes |
| `SITE_BENCHMARK_SLOTS` | the measurements which run at once on the held node, 2 for the two channels |
| `SITE_BENCHMARK_CPUS_PER_SLOT` | the CPUs one measurement pins to, 8 as on the benchmark machine |
| `SITE_BENCHMARK_CPU_SETS` | the CPU sets of the slots by hand, as `0-7;64-71`; derived from the topology of the node without |
| `SITE_BENCHMARK_MAX_LOAD`, `SITE_BENCHMARK_TIMEOUT` | the wait for a quiet machine, the load raised to admit the sibling slots |
| `SITE_PYTHON` | the interpreter the scripts of the harness run on (3.10 or newer); empty resolves `python3` and then the python of uv |
| `SITE_MODULES` | the modules `site.sh` loads when it resolves the site, empty for a site which needs none |
| `SITE_SBATCH_EXTRA` | the flags every `sbatch` of the site gets |
| `SITE_MAX_ARRAY_CONCURRENT` | the `%n` of the array, how many of its tasks run at once |
| `SITE_UNIT_ATTEMPTS` | how often a unit of the array is attempted when it fails, 1 by default |
| `SITE_PYTHON_OPTIONAL` | set by the bootstrap and by no profile: the job which installs a python may run before there is one |

Where a profile and the plan both say something, the profile wins for the allocation and the plan wins for the measurement. `sites/hu-hpc.env` is the profile of a real cluster; a new site is a copy of it with its own partitions, run root and node size, and needs no change anywhere else. A profile may also live outside this checkout: `site.sh` takes a path as well as a name.

## The jobs

```bash
scripts/slurm/submit.sh --site hu-hpc --scope full --dry-run   # the command lines, nothing submitted
scripts/slurm/submit.sh --site hu-hpc --scope full             # the whole run
scripts/slurm/submit.sh --site hu-hpc --only bootstrap         # one job of it
scripts/slurm/submit.sh --site hu-hpc --only corpora --run <run root>   # another job of that run
scripts/slurm/submit.sh --site hu-hpc --only corpora --run <run root> --resume   # the units which are missing
```

The harness runs its own python (the plan module, `cpuset.py`) on `SITE_PYTHON`, resolved when the site is: the python the bootstrap installed into the run root with uv, else the first `python3` of 3.10 or newer on the host, else the python of uv. The bootstrap may run before there is one, since installing uv and a python is its first step. On the submit host, `uv python install 3.14` once, or name an interpreter in `SITE_PYTHON`.

Loading a python module instead looks simpler and is not: it puts a second interpreter ahead of the project's on PATH, and the build scripts of the native paths call `python` by name. On hu-hpc the module python answered them with a stdlib it could not load. `SITE_PYTHON` is not the python of a measurement either: every measurement runs through `uv run` in the environment of its checkout, whose interpreter the lock pins.

`--run` joins the run of an earlier submission instead of making one, which is how the steps of a run are submitted one at a time: the run root is where `plan.tsv`, `channels.txt`, `source.json` and every build and cache of the run live, so a job which does not join it would find none of them. A run which is joined keeps the channels it was made with, which are the ones its bootstrap built the checkouts for.

`submit.sh` makes a run root named after the time and the scope, writes `plan.tsv` and `channels.txt` into it and submits up to five jobs. The bootstrap comes first and every other job depends on it (`afterok`); the array, the benchmark and the fixtures then run beside each other, and the collection waits for all of them whether or not they succeeded (`afterany`). A job is left out when the run has no work for it: a scope without units submits no array, a scope without units or channels no benchmark, and the fixtures replace the array for the scope `native-fixtures`, whose run has nothing for the collection to publish and submits none.

- `bootstrap.sbatch` installs uv and the pinned python into the run root, installs the rust toolchain with rustup where the host has no cargo (hu-hpc carries gcc, cmake and make but no rust and offers no module for it), installs the wasi-sdk where the host has none (a benchmark channel resolves sbmlsim-core to a git revision, whose build compiles the engine to wasm32-wasip1), places a checkout per kind of job, installs the environments from the lock, builds every native path and every from-source engine into the cache (the C++ harness against the libroadrunner of the commit of the installed wheel, so both paths run one build, its workspace an entry of the run root's cache per commit as the cache of the workflow holds it), fetches the corpora and records the engines of every environment in `engines/<checkout>.json`, each with the channel it belongs to. Every step is skipped when its marker exists and writes that marker only after it succeeded, so a bootstrap which failed or was evicted resumes where it stopped. It compiles so that nothing else has to.
- `corpora.sbatch` is the job array. A task reads its line of `plan.tsv` and runs the arguments of its unit into `measurements/<unit key>`, so no two tasks race; an index the plan has no line for ends the task naming it, which is what a plan changed between the submission and the run would otherwise hide.
- `benchmark.sbatch` holds a whole node and measures every channel on it at once, one per slot (below).
- `fixtures.sbatch` replaces the array for the scope `native-fixtures`: it records the two release fixtures of the native paths at the versions of the lock, which it reads from the lock and compares with the installed ones.
- `collect.sbatch` runs `collect.sh` once every other job is done, whether or not they succeeded.

Each benchmark channel needs a checkout of its own: `scripts/benchmark/run.sh` rewrites `pyproject.toml`, `uv.lock` and `native/rust/Cargo.*` of the checkout it runs in, so two channels in one checkout would overwrite each other and the array as well. `BENCHMARK_BUILD_ONLY=1` is how the bootstrap warms a channel without measuring it.

## Why both channels are measured at the same time

A cluster gives a whole node after a wait, and two whole nodes after a much longer one, so measuring the channels one after the other doubles the wall clock of the run and measuring them on two nodes delays its start. The benchmark job therefore holds one node and runs one channel per slot: a set of `SITE_BENCHMARK_CPUS_PER_SLOT` CPUs of one NUMA node, taken from a different socket per slot where there is more than one and never two hardware siblings of a core (`cpuset.py`, which reads the topology of the node). Two channels then share neither an L3 instance nor a memory controller, and the measurement takes the wall clock of a single channel.

The comparison stays sound because the engines take turns within a model: a load which outlasts their turns reaches every engine of a comparison alike, and a sibling channel on the other socket is such a load, steady for hours and the same for every engine and model. The relative tables and the lower row of every figure, which the dashboard leads with, are unaffected; the absolute times carry a small constant, and the note of the published run says so. What the harness does not do is put two slots on one socket, or share the node with the jobs of other people: either would reach the engines unequally.

A site may take a unit down from outside the run. systemd's `RemoveIPC` is at its default `yes` on hu-hpc, so the POSIX semaphores of the user are removed when one of their sessions on a node ends, and an array task whose sibling on that node finishes loses the semaphores of its live worker pool: the pool dies at its startup with `BrokenProcessPool` and the unit fails after seconds, which is what three of the 22 units of the first run did. The wipe is transient, so `SITE_UNIT_ATTEMPTS` says how often a unit of the array is attempted; every attempt runs the settings of its line of the plan, so a measurement never depends on which attempt produced it. A benchmark channel is never attempted again: its runner resolves the engines of its channel itself and a second attempt would run beside no sibling slot, so it would measure something other than the note of the run says. A channel which failed is a job to submit again (`--only benchmark`), which measures both channels as the first one did. A site whose `RemoveIPC` is `no`, or which gives a job its own node, needs no second attempt.

The checkouts of a run stay at the commit `source.json` records: every unit of a run measures one version of the source, and a resubmission does not move them, since a run whose units are half measured must not mix versions. The job scripts are the ones of the source which submits (`HARNESS`), so a fix to the harness reaches a run which is already going, while a fix to the package waits for the next run. The recorder of the fixtures follows the job scripts for the same reason, and records the commit of the checkout as the producer.

## Collecting and publishing

`collect.sh --run <run root> --site <site>` reads `plan.tsv` of the run, compares its units with the ones which have measurements and refuses to publish a run which is not complete, naming what is missing. It is the plan of the run and never a fresh plan of the scope, so a run submitted with `--shards` is collected as it was measured.

It then checks every measured unit against the baselines with the engines of its own group, as a job of the workflow does and for the same reason (`core` is measured in three groups of every corpus and checked in one of them): a unit which measures a whole corpus with `--full` and its corpus, so a model the run lost is a difference, and a shard without them, since `--full` of a shard would report every model of the corpus the shard does not measure. The shards of a corpus and group are then checked once together with `--full`, which is the check that finds a lost or half measured shard, as the job `shards` of the workflow does.

A unit which differs from its baselines refuses to publish, as a missing one does; `--allow-partial` publishes anyway, for a run whose differences and missing units are known. The report is written either way, so there is something to read before deciding.

The corpora and every measured channel are published into a clone of the branch `results` in the run root, each with a note of its own kind: the corpora name the array which measured them (the tasks, their CPUs and memory, how many ran at once and that they share the nodes of the partition, so a reader knows the wall clock of a unit is measured under the load of its node), and the benchmark names the held node and its pinned slots. A collection which found nothing to commit says so instead of reporting a published run.

It pushes nothing. The clone is read-only and the commit stays in the run root, so no credential of the published results is ever needed on a cluster: bring the run root back and push from a workstation, or pass `--push` where a credential is in place. A benchmark channel which did not finish is a job to submit again, and the corpora of the same run are published without it.

## The files

| File | What it is |
|---|---|
| `site.sh` | resolves a site and exports its keys |
| `sites/default.env` | the defaults and the list of the documented keys |
| `sites/hu-hpc.env` | the profile of the HPC cluster of the Humboldt-Universität zu Berlin |
| `cpuset.py` | the CPU set of every benchmark slot, from the topology of the node |
| `bootstrap.sbatch` | the run root, resumable, with every build warm |
| `corpora.sbatch` | one work unit of a corpus, as a task of the array |
| `benchmark.sbatch` | the channels, side by side on a node the run holds |
| `fixtures.sbatch` | the release fixtures of the native paths |
| `collect.sh` | the coverage, the baselines, the report and the publishing |
| `collect.sbatch` | the collection as a job, so it waits for the others |
| `submit.sh` | the one command which submits a run |

Slurm copies a batch script into the spool directory of its job and runs that copy, so a job script cannot find the harness beside itself: `submit.sh` exports `HARNESS`, the directory of `scripts/slurm`, and a job which is started without it says so. That is also how a job started by hand finds the harness: `HARNESS=... sbatch scripts/slurm/corpora.sbatch`.
