r"""Write the fixture of published results which the tests of the dashboard read.

    uv run --no-sync python scripts/dashboard_fixture.py SMOKE NATIVE [--out tests/data/published]

`SMOKE` is a run of the smoke sets of the five corpora on the four engines with
their time courses, `NATIVE` a run of the native benchmark on its model sets
`benchmark` and `dosing` and three entries of BioModels through its four paths
with its check:

```bash
for c in sbml-testsuite petab-testsuite petab-benchmark biomodels complex-models; do
  uv run --no-sync python -m sbmlsim_compare run $c --smoke --timecourses \
      --engines core roadrunner copasi amici --out smoke
done
uv run --no-sync python -m sbmlsim_compare native tasks benchmark --out tasks
uv run --no-sync python -m sbmlsim_compare native tasks dosing --out tasks
uv run --no-sync python -m sbmlsim_compare native tasks biomodels --out tasks \
    --models BIOMD0000000001 BIOMD0000000010 BIOMD0000000012
uv run --no-sync python -m sbmlsim_compare native python tasks --out native
native/rust/target/release/sbmlsim-compare-native --out native tasks
native/cpp/build/sbmlsim-compare-cpp --out native tasks
uv run --no-sync python -m sbmlsim_compare native check native --tasks tasks --allow-other-build
```

The fixture is two published runs of these measurements a week apart: the
first of the core, roadrunner and COPASI on the corpora and of the benchmark
and the dosed simulations of the native benchmark, the second of all of
them, so the history has a change. Its runs name no commit and no workflow
run; it is test data and never published.
"""

from __future__ import annotations

import argparse
import datetime
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sbmlsim_compare import publish  # noqa: E402


def main() -> int:
    """Write the fixture, see the module."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("smoke", type=Path)
    parser.add_argument("native", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "tests/data/published")
    args = parser.parse_args()
    if args.out.exists():
        shutil.rmtree(args.out)
    first = [
        *sorted(
            p
            for corpus in args.smoke.iterdir()
            for p in corpus.iterdir()
            if p.name in ("core", "roadrunner", "copasi")
        ),
        args.native / "benchmark",
        args.native / "dosing",
    ]
    created = datetime.datetime(2026, 11, 22, 6, 0, tzinfo=datetime.UTC)
    for run, inputs, when in (
        ("fixture-1", first, created),
        ("fixture-2", [args.smoke, args.native], created + datetime.timedelta(days=7)),
    ):
        published = publish.publish(
            inputs, args.out, run, trigger="fixture", created=when
        )
        print(f"{published.directory}: {publish.size_text(published.run['bytes'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
