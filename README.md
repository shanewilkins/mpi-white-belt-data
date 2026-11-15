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
