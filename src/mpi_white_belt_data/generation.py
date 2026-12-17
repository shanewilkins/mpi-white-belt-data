"""Explicit generation adapters for the book's registered synthetic cases."""

from __future__ import annotations

import importlib.metadata
import json
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

from mpi_white_belt_data.catalog import (
    CaseError,
    case_contract,
    check_dataset,
    generation_config,
    sha256,
    source_file,
)
from mpi_white_belt_data.contracts import DMVConfig, WashConfig


def generate(case_id: str, *, output: Path, seed: int | None = None) -> Path:
    """Reproduce maintained configurations into a new directory; never overwrite."""
    definition = case_contract(case_id)
    if definition.kind == "external":
        raise CaseError(
            "External observations cannot be regenerated synthetically; use their documented collection tooling explicitly"
        )
    if output.exists() or output.is_symlink():
        raise CaseError(f"Generation destination already exists: {output}")
    config = generation_config(case_id)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".case-generate-", dir=output.parent
    ) as temporary:
        stage = Path(temporary) / "payload"
        stage.mkdir()
        if isinstance(config, WashConfig):
            from mpi_white_belt_data.cases.washnfold.model import simulation

            if seed is not None and seed != config.base_seed:
                raise CaseError(
                    "Wash n' Fold uses matched per-replication seeds from config/baseline.yml"
                )
            if (config.base_seed, config.calendar_year_seed) != (
                simulation.BASE_SEED,
                simulation.CALENDAR_YEAR_SEED,
            ):
                raise CaseError(
                    "Wash n' Fold seed configuration disagrees with its model"
                )
            params = simulation.SimulationParameters(**config.parameters.model_dump())
            scenarios = tuple(
                simulation.Scenario(**item.model_dump()) for item in config.scenarios
            )
            frames = simulation.simulate_experiment(
                config.replications, params, scenarios
            )
            simulation.export_experiment(*frames, params=params, output_dir=stage)
            simulation.simulate_calendar_year(params, scenarios).to_csv(
                stage / "washnfold_calendar_year_metrics.csv", index=False
            )
            from mpi_white_belt_data.table_validation import validate_washnfold_tables

            validate_washnfold_tables(stage, parameters=config.parameters)
        elif isinstance(config, DMVConfig):
            from mpi_white_belt_data.cases.dmv.model.dmv_des import (
                Scenario,
                simulate_scenario,
            )

            before_values = config.before.model_dump()
            after_values = config.after.model_dump()
            for values in (before_values, after_values):
                if values["closure"] is not None:
                    values["closure"] = tuple(values["closure"])
            before = Scenario(**before_values)
            after = Scenario(**after_values)

            results = {
                "before": asdict(
                    simulate_scenario(
                        before,
                        days=config.days,
                        seed=config.before_seed if seed is None else seed,
                    )
                ),
                "after": asdict(
                    simulate_scenario(
                        after,
                        days=config.days,
                        seed=config.after_seed if seed is None else seed + 1,
                    )
                ),
            }
            (stage / "comparison.json").write_text(json.dumps(results, indent=2) + "\n")
        else:
            raise CaseError(f"No generation adapter for {case_id}")
        # Generation is an experiment until its provenance and identity are adopted.
        # Do not label a different seed's output as the pinned dataset release.
        (stage / "generation.json").write_text(
            json.dumps(
                {
                    "case_id": case_id,
                    "configuration": config.model_dump(mode="json", exclude_unset=True),
                    "seed_override": seed,
                    "python": sys.version,
                    "runtime_versions": {
                        name: importlib.metadata.version(name)
                        for name in (
                            {
                                "washnfold": ("numpy", "pandas", "simpy"),
                                "dmv": ("numpy",),
                            }.get(case_id, ())
                        )
                    },
                    "source_sha256": {
                        name: sha256(source_file(case_id, name))
                        for name in definition.sources
                    },
                    "files": {
                        path.name: sha256(path) for path in sorted(stage.iterdir())
                    },
                    "status": "unpublished generation; compare before adopting as a dataset version",
                },
                indent=2,
            )
            + "\n"
        )
        if output.exists():
            raise CaseError(f"Generation destination already exists: {output}")
        stage.rename(output)
    return output


def compare_generation(case_id: str, output: Path, *, root: Path | None = None) -> bool:
    manifest = check_dataset(case_id, root=root)
    return bool(manifest["files"]) and all(
        (output / item["path"]).is_file()
        and sha256(output / item["path"]) == item["sha256"]
        for item in manifest["files"]
    )
