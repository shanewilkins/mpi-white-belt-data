"""Typed White Belt authoring contracts; legacy v1 exchange schemas stay frozen."""

from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from pydantic.json_schema import SkipJsonSchema

Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Identifier = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
Version = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")]
NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
PositiveInt = Annotated[int, Field(gt=0)]
Count = Annotated[int, Field(ge=0)]
Probability = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


def safe_relative_path(value: str) -> str:
    pure = PurePosixPath(value)
    if (
        not value
        or "\\" in value
        or ":" in value
        or pure.is_absolute()
        or any(part in {"", ".", ".."} for part in value.split("/"))
    ):
        raise ValueError("must be a confined relative path")
    return value


RelativePath = Annotated[str, AfterValidator(safe_relative_path)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, validate_default=True)


class DatasetPin(Contract):
    version: Version
    manifest_sha256: Digest


class Archive(Contract):
    url: Annotated[str, Field(pattern=r"^https://")]
    sha256: Digest


class CaseDefinition(Contract):
    schema_version: Annotated[int, Field(ge=1, le=1)]
    id: Identifier
    title: Annotated[str, Field(min_length=1)]
    kind: Literal["simulation", "synthetic", "external"]
    sources: Annotated[
        list[RelativePath], Field(min_length=1, json_schema_extra={"uniqueItems": True})
    ]
    chapters: list[str]
    dataset: DatasetPin | None
    entry_points: dict[str, RelativePath]
    # Defaults support internal use; exclude_unset preserves the v1 dictionary API.
    archive: Archive | SkipJsonSchema[None] = None
    aliases: dict[str, RelativePath] = Field(default_factory=dict)
    learner_files: dict[RelativePath, RelativePath] = Field(default_factory=dict)

    @model_validator(mode="after")
    def unique_sources(self) -> Self:
        if len(self.sources) != len(set(self.sources)):
            raise ValueError("sources must be unique")
        if "archive" in self.model_fields_set and self.archive is None:
            raise ValueError("archive must be an object when supplied")
        return self


class DatasetFile(Contract):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        validate_default=True,
        json_schema_extra={
            "dependentRequired": {"rows": ["columns"], "columns": ["rows"]}
        },
    )
    path: RelativePath
    sha256: Digest
    bytes: Count
    rows: Count = 0
    columns: list[str] = Field(
        default_factory=list, json_schema_extra={"uniqueItems": True}
    )

    @model_validator(mode="after")
    def paired_table_shape(self) -> Self:
        if ("rows" in self.model_fields_set) != ("columns" in self.model_fields_set):
            raise ValueError("rows and columns must be supplied together")
        if len(self.columns) != len(set(self.columns)):
            raise ValueError("columns must be unique")
        return self


class DMVScenario(Contract):
    name: Annotated[str, Field(min_length=1)]
    customers: PositiveInt
    operating_minutes: Positive
    mean_service_minutes: Positive
    service_cv: NonNegative
    arrival_pattern: Literal["poisson", "appointments"]
    appointment_arrival_cv: Positive = 0.5
    closure: Annotated[list[float], Field(min_length=2, max_length=2)] | None = None

    @model_validator(mode="after")
    def valid_closure(self) -> Self:
        if self.closure is not None and not (
            0 <= self.closure[0] < self.closure[1] <= self.operating_minutes
        ):
            raise ValueError("closure must fall within operating minutes")
        return self


class DMVConfig(Contract):
    days: PositiveInt
    before_seed: Count
    after_seed: Count
    before: DMVScenario
    after: DMVScenario


class WashParameters(Contract):
    operating_minutes: Positive
    arrival_window_minutes: Positive
    mean_interarrival_minutes: Positive
    policy_cutoff_minute: NonNegative
    promised_ready_minute: Positive
    employee_capacity: PositiveInt
    washer_capacity: PositiveInt
    dryer_capacity: PositiveInt
    folder_capacity: PositiveInt
    washer_nominal_capacity_lb: Positive
    washer_planned_load_lb: Positive
    requires_separate_wash_probability: Probability
    batch_order_threshold: PositiveInt
    batch_max_wait_minutes: Positive
    notification_threshold: PositiveInt
    notification_max_wait_minutes: Positive
    pull_wip_limit: PositiveInt
    duration_cv: NonNegative
    rework_probability: Probability
    current_wash_setup_low: NonNegative
    current_wash_setup_high: NonNegative
    future_wash_setup_low: NonNegative
    future_wash_setup_high: NonNegative
    dry_transfer_minutes_per_load: NonNegative
    fold_packaging_setup_minutes: NonNegative
    staging_share_of_final_service: Probability

    @model_validator(mode="after")
    def consistent_bounds(self) -> Self:
        if not (
            self.policy_cutoff_minute
            <= self.arrival_window_minutes
            <= self.operating_minutes
        ):
            raise ValueError(
                "cutoff, arrival window, and operating day are inconsistent"
            )
        if self.promised_ready_minute > self.operating_minutes:
            raise ValueError("promise must fall within the operating day")
        if self.washer_planned_load_lb > self.washer_nominal_capacity_lb:
            raise ValueError("planned load exceeds nominal capacity")
        if (
            self.current_wash_setup_low > self.current_wash_setup_high
            or self.future_wash_setup_low > self.future_wash_setup_high
        ):
            raise ValueError("setup lower bound exceeds upper bound")
        return self


class WashScenario(Contract):
    name: Annotated[str, Field(min_length=1)]
    release_policy: Literal["serial_batch", "pull"]
    notification_policy: Literal["batch", "immediate"]
    setup_policy: Literal["shared_jug", "point_of_use"]


class WashConfig(Contract):
    base_seed: Count
    calendar_year_seed: Count
    replications: PositiveInt
    # The maintained generator implements a fixed 52-Friday calendar.
    calendar_weeks: Annotated[int, Field(ge=52, le=52)]
    parameters: WashParameters
    scenarios: Annotated[list[WashScenario], Field(min_length=1)]

    @model_validator(mode="after")
    def unique_scenarios(self) -> Self:
        names = [scenario.name for scenario in self.scenarios]
        if len(names) != len(set(names)):
            raise ValueError("scenario names must be unique")
        if not {"current_batch", "future_pull_5s"}.issubset(names):
            raise ValueError(
                "maintained export requires current_batch and future_pull_5s scenarios"
            )
        return self


class PreservedProvenance(Contract):
    baseline_source_commit: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    baseline_lockfile_sha256: Digest
    baseline_receipt: RelativePath
    classification: Literal["simulation"]
    generation: WashConfig
    runtime_versions: Annotated[
        dict[str, Annotated[str, Field(min_length=1)]], Field(min_length=1)
    ]


class DatasetManifest(Contract):
    schema_version: Annotated[int, Field(ge=1, le=1)]
    case_id: Literal["washnfold"]
    version: Version
    data_schema: Literal["washnfold-preserved-v1"]
    observation_window: Annotated[str, Field(min_length=1)]
    provenance: PreservedProvenance
    files: Annotated[list[DatasetFile], Field(min_length=1)]

    @model_validator(mode="after")
    def unique_files(self) -> Self:
        names = [item.path for item in self.files]
        if len(names) != len(set(names)) or "manifest.json" in names:
            raise ValueError(
                "manifest file paths must be unique and exclude manifest.json"
            )
        return self


SCHEMA_MODELS: dict[str, type[BaseModel]] = {
    "white-belt-case-v1.json": CaseDefinition,
    "white-belt-dataset-v1.json": DatasetManifest,
    "dmv-config-v1.json": DMVConfig,
    "washnfold-config-v1.json": WashConfig,
}


def export_schemas(directory: Path, *, check: bool = False) -> None:
    for filename, model in SCHEMA_MODELS.items():
        expected = (
            json.dumps(model.model_json_schema(), indent=2, sort_keys=True) + "\n"
        )
        destination = directory / filename
        if check:
            if not destination.is_file() or destination.read_text() != expected:
                raise ValueError(f"Generated schema is stale: {destination}")
        else:
            directory.mkdir(parents=True, exist_ok=True)
            destination.write_text(expected)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    export_schemas(Path(__file__).parent / "schemas", check=args.check)


if __name__ == "__main__":
    main()
