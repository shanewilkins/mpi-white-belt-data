# White Belt course materials

Canonical Wash n' Fold and DMV case sources, configuration, documentation, and selected evidence live here.
This package is independent of the book, LMS, theme, and publication tooling.
White Belt students are not required to execute these materials.

Use Python 3.15 and uv. For resource discovery and verification:

```bash
uv sync --locked --no-dev
uv run --locked --no-dev mpi-white-belt-data list
uv run --locked --no-dev mpi-white-belt-data check washnfold
```

For maintainers running the case tests or generators:

```bash
uv sync --locked --extra generation
uv run --locked --extra generation pytest
uv run --locked --extra generation ruff check .
uv run --locked --extra generation ruff format --check .
uv run --locked --extra generation ty check
uv run --locked tach check
```

`src/mpi_white_belt_data/cases/` holds case implementation and configuration.
`docs/<case>/` holds scenarios, dictionaries, and provenance.
`data/<case>/<version>/` holds selected evidence; do not edit an adopted version in place.
The small Wash n' Fold 1.0.0 evidence bundle is included in the wheel as well as Git.
`releases/` records migration and package identities.

Public APIs in `mpi_white_belt_data.catalog` discover cases, verify evidence, resolve selected files, and enumerate cache invalidation inputs.
An explicit `root` argument selects alternate prepared evidence; it never falls back to bundled evidence if the requested root is missing or corrupt.
Imports, discovery, and verification perform no downloads and no simulation generation.
`mpi-white-belt-data generate dmv --output <new-directory>` explicitly runs an experiment when the generation extra is installed.
A generated experiment is not an adopted dataset release.

This repository initially preserves the book's selected evidence and case calculations.
Publication-only notebooks, chapter text, rendering, and generic worksheet formatting remain in the book.
General analytics and FLO behavior remain in their existing upstream packages.

Personal experiments belong under ignored `work/<case>/`, never over maintained inputs.
Keep a separate backup: ignored work is not backed up by Git.
For an upgrade, use a fresh checkout beside the previous one and transfer personal work deliberately.
A full interactive learner workflow and automated personal-work export are not part of this White Belt pilot.

## Validation responsibilities

The base package uses Pydantic models for case metadata, the selected dataset manifest/provenance, and generator configuration.
`case_contract`, `manifest_contract`, and `generation_config` return typed objects.
The older dictionary APIs remain compatibility projections and preserve the existing serialized field structure.
Reading and validating metadata never rewrites the pinned manifest or case evidence.
Strict validation rejects unknown fields, ambiguous YAML keys, unsafe paths, malformed hashes, unsupported configuration, and incomplete provenance.

The generic `case-v1.json` and `dataset-v1.json` files remain frozen exchange contracts for existing book consumers.
White Belt's stricter authoring profiles are defined once in `contracts.py`; the `white-belt-*.json` and configuration schemas are generated outputs.
The generated schemas represent structural/scalar constraints; named runtime validators also enforce relationships such as closure bounds and unique file paths.
They do not redefine the generic v1 protocol for other cases.

To regenerate or verify the generated schemas:

```bash
uv run --locked python -m mpi_white_belt_data.contracts
uv run --locked python -m mpi_white_belt_data.contracts --check
```

Ordinary `check` operations verify metadata, hashes, file inventory, columns, and row counts without importing Pandera, Polars, or simulation dependencies.
A checksum confirms an adopted artifact's identity; accepting a new release also requires semantic table validation.

```bash
uv sync --locked --extra validation --no-dev
uv run --locked --extra validation --no-dev mpi-white-belt-data validate washnfold
```

The validation extra supplies Pandera with its Polars backend.
It checks the primary event log and order summary for exact columns, types, permitted missingness, numeric bounds, identifiers, and categories.
Named domain checks reconcile chronology, displayed durations, promise outcomes, order membership/counts, parallel machine-load spans, and value-added time.
Empty Load IDs on non-machine records and empty Notes are legitimate; `NA` is a real promise-status category.
Validation does not fill, drop, coerce, or silently clean evidence.
The generation extra includes table-validation dependencies and validates the exported tables before exposing a completed experiment directory.
Existing simulation dataclasses and numerical algorithms are unchanged.

CI runs schema freshness checks, full validation of the selected release, invalid-input tests, and all existing model tests.
The schema freshness check also runs in pre-commit.
