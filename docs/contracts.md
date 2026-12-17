# White Belt contract validation

There are three distinct checks with different owners and costs.

| Check | Authority | When it runs |
|---|---|---|
| Case, manifest/provenance, and configuration structure | Pydantic authoring models in `contracts.py` | Base discovery/check APIs and explicit generation |
| Adopted artifact identity | Selected manifest hash, file hashes, inventory, headers, row counts | Ordinary selected-data access and release validation |
| Primary table structure and meaning | Pandera/Polars schemas and named domain checks in `table_validation.py` | Explicit release validation and generation before exposing completed output |

## Typed APIs and compatibility

`case_contract`, `manifest_contract`, and `generation_config` return typed models.
The established `case_definition` and `check_dataset` dictionary interfaces remain compatible projections with unset defaults omitted.
A parsed object is not written back over the manifest or evidence files.
Models reject rather than silently repair malformed authoring input.
CSV parsing constructs typed tables; validation does not coerce columns, drop rows/columns, or impute missing data.

The old generic `case-v1.json` and `dataset-v1.json` exchange schemas remain byte-for-byte unchanged.
They are versioned compatibility specifications also used by the book's other cases, not independently edited alternatives to the new models.
The White Belt producer profile adds explicit provenance/configuration requirements and relational constraints beyond that generic envelope.
Generated `white-belt-case-v1.json`, `white-belt-dataset-v1.json`, `dmv-config-v1.json`, and `washnfold-config-v1.json` are derived from the Pydantic definitions.
CI and pre-commit reject stale exports.
Generated JSON schemas expose structural/scalar constraints; runtime validators also enforce relationships that are not completely expressible in those exports.
Fixtures document both compatibility with existing v1 inputs and deliberate additional producer guarantees.

## Scope of table rules

The event log permits repeated Order IDs because each row describes an activity occurrence, sometimes for one parallel machine load.
Order summaries require unique Order IDs.
An empty Load ID on a non-machine activity and empty Notes are legitimate missing values.
`NA` is a meaningful category for promise outcomes when an order is outside the promised population.
Do not convert it into missing data or treat all missing cells as corruption.

Named checks reconcile event chronology and displayed durations, order timing and promise flags, cross-table membership/counts, parallel machine spans, and value-added time.
The numeric tolerance is only for floating-point arithmetic, not a repair or rounding allowance for inconsistent evidence.
Simulation mechanisms remain unchanged and retain their existing behavior tests.
These are producer-acceptance rules for this maintained evidence profile, not universal claims about all real operational data.

## Commands

```bash
uv run --locked --no-dev mpi-white-belt-data check washnfold
uv run --locked --extra validation --no-dev mpi-white-belt-data validate washnfold
uv run --locked python -m mpi_white_belt_data.contracts --check
```

A successful lightweight check proves a selected artifact matches its identity; it does not substitute for validating a newly authored release.
Generation includes full primary-table validation before atomically exposing its output directory.
Changing adopted evidence or its serialized contract requires a separate versioned decision; this hardening slice preserves dataset 1.0.0 exactly.
