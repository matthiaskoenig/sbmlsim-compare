"""Print the Python engine groups for a trusted corpus dispatch."""

import argparse
import json

CORPORA = [
    "sbml-testsuite",
    "petab-testsuite",
    "petab-benchmark",
    "biomodels",
    "complex-models",
]


def matrix(scope: str) -> list[dict]:
    """List each measurement job once, splitting the large AMICI corpus."""
    if scope in {"native-profile", "native-fixtures"}:
        return []
    if scope == "runner-smoke":
        return [
            {
                "corpus": "complex-models",
                "name": "runner-smoke",
                "engines": "core roadrunner copasi amici opencor",
            }
        ]
    rows = []
    selected = {
        "biomodels-python": ["biomodels"],
        "petab-python": ["petab-testsuite", "petab-benchmark"],
    }
    for corpus in selected.get(scope, CORPORA):
        for name in ("core roadrunner copasi", "amici", "opencor"):
            row = {
                "corpus": corpus,
                "name": name,
                "engines": name if name.startswith("core ") else f"core {name}",
                "checked": name,
                "extras": "--extra dev --extra amici"
                if name == "amici"
                else "--extra dev",
            }
            if corpus == "biomodels" and name == "amici":
                rows.extend(
                    {**row, "shard": f"{part}/8", "part": part} for part in range(1, 9)
                )
            else:
                rows.append(row)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "scope",
        choices=(
            "full",
            "biomodels-python",
            "petab-python",
            "runner-smoke",
            "native-profile",
            "native-fixtures",
        ),
    )
    print(json.dumps(matrix(parser.parse_args().scope)))
