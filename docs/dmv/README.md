# DMV appointment and queue comparison

Start with [the scenario](scenario.md), [data dictionary](data_dictionary.md), and [provenance](provenance.md).
Canonical Python implementation and configuration live in `src/mpi_white_belt_data/cases/dmv/model/` and `config/`.
The adjacent `case.yml` selects the maintained evidence identity.

From the White Belt repository root:

```console
uv run --locked --no-dev mpi-white-belt-data check dmv
```

Checking uses selected local evidence and never downloads or regenerates it.
See [the repository guide](../../README.md) for optional generation dependencies and explicit experiment commands.
Publication-only notebooks, rendering, and worksheet formatting remain in the book repository.
