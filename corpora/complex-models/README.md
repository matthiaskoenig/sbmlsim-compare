# The complex models

The models of pkdb_models which the corpus `complex-models` simulates on every engine, copied from the public release repository of every model: the SBML files of a release as it published them, unchanged, and the simulations of their panels (`simulations.json`), which `sbmlsim_compare.corpora.releases` derives from the panels the SBML declares. `SOURCES.json` of a project names the repository, the release, its commit, the path and the SHA-256 of every file and the license. This file is written by the refresh and not by hand.

| project | repository | release | commit | variants | license | copyright | DOI |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `hctz` | [hctz-model](https://github.com/matthiaskoenig/hctz-model) | [0.15.3](https://github.com/matthiaskoenig/hctz-model/releases/tag/0.15.3) | `62c75d022e5c` | hctz_body_flat | CC BY-SA 4.0 | © 2024-2026 Amanda Schwaiger and Matthias König | [10.5281/zenodo.15427418](https://doi.org/10.5281/zenodo.15427418) |
| `icg` | [icg-model](https://github.com/matthiaskoenig/icg-model) | [1.3.0](https://github.com/matthiaskoenig/icg-model/releases/tag/1.3.0) | `32709bb77475` | icg_body_flat, icg_body | CC BY-SA 4.0 | © 2021-2026 Adrian Köller and Matthias König | [10.5281/zenodo.5552397](https://doi.org/10.5281/zenodo.5552397) |
| `machine_perfusion` | [machine_perfusion-model](https://github.com/matthiaskoenig/machine_perfusion-model) | [0.1.0](https://github.com/matthiaskoenig/machine_perfusion-model/releases/tag/0.1.0) | `8a7f8a2d22d5` | machine_perfusion_liver_flat | CC BY-SA 4.0 | © 2026 Matthias König |  |
| `rapamycin` | [rapamycin-model](https://github.com/matthiaskoenig/rapamycin-model) | [0.7.1](https://github.com/matthiaskoenig/rapamycin-model/releases/tag/0.7.1) | `43bbb9c5e99e` | rapamycin_body_flat | CC BY-SA 4.0 | © 2025-2026 Monika Jesionek and Matthias König | [10.5281/zenodo.17091694](https://doi.org/10.5281/zenodo.17091694) |

The models are licensed by their authors under the licenses above, whose texts are [`cc-by-sa-4.0.txt`](cc-by-sa-4.0.txt); the files are copies of the releases without changes, and `simulations.json` of a project is derived from its models and shared under the same license.

Copy the newest releases, or a given one, and derive the simulations again with the installed sbmlsim:

```bash
uv run --no-sync python scripts/refresh_complex_models.py [PROJECT ...] [--release PROJECT=TAG]
```

A refresh changes the version of the corpus, and the baselines of the complex models are recorded again, see `docs/corpora.md`.
