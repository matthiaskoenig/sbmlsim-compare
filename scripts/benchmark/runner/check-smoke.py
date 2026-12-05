"""Require a passing timed demo and core agreement from every Python engine."""

import sys
from pathlib import Path

from sbmlsim_compare import measurement

expected = {"core", "roadrunner", "copasi", "amici", "opencor"}
documents = list(measurement.read(Path(sys.argv[1])))
found = [d["engine"]["name"] for d in documents]
if len(documents) != len(expected) or set(found) != expected:
    sys.exit(f"Expected one demo measurement from each engine, got {found}")
for d in documents:
    engine = d["engine"]["name"]
    if (
        d["model"]["id"] != "benchmark/demo"
        or d["status"]["code"] != "ok"
        or d["status"]["outcome"] != "pass"
    ):
        sys.exit(f"{engine}: {d['model']['id']} {d['status']}")
    if not d["timings"].get("simulate", {}).get("median", 0) > 0:
        sys.exit(f"{engine}: missing simulation timing")
    if (
        engine != "core"
        and (d["agreement"].get("core") or {}).get("passed") is not True
    ):
        sys.exit(f"{engine}: {d['agreement']}")
