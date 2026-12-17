from __future__ import annotations

import copy
import json

import jsonschema
import pytest
import yaml
from pydantic import ValidationError

from mpi_white_belt_data import catalog, contracts, generation


@pytest.fixture
def case_value():
    return yaml.safe_load(catalog.source_file("washnfold", "case.yml").read_text())


@pytest.fixture
def manifest_value():
    return json.loads(
        (catalog.dataset_directory("washnfold") / "manifest.json").read_text()
    )


def test_typed_metadata_projects_to_the_exact_existing_dictionary(
    case_value, manifest_value
):
    assert catalog.case_definition("washnfold") == case_value
    assert catalog.check_dataset("washnfold") == manifest_value
    pin = catalog.case_contract("washnfold").dataset
    assert pin is not None
    assert pin.version == "1.0.0"
    assert (
        catalog.manifest_contract("washnfold").provenance.generation.replications == 100
    )


@pytest.mark.parametrize(
    "mutation",
    [
        lambda x: x.update(unexpected=True),
        lambda x: x.update(title=7),
        lambda x: x.update(schema_version="1"),
        lambda x: x.update(kind="unknown"),
        lambda x: x["dataset"].update(manifest_sha256="broken"),
        lambda x: x.pop("dataset"),
    ],
)
def test_legacy_and_typed_case_contract_reject_shared_invalid_inputs(
    case_value, mutation
):
    mutation(case_value)
    legacy = json.loads((catalog.PACKAGE_ROOT / "schemas/case-v1.json").read_text())
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(case_value, legacy)
    with pytest.raises(ValidationError):
        contracts.CaseDefinition.model_validate(case_value)


@pytest.mark.parametrize(
    "mutation",
    [
        lambda x: x["files"][0].update(bytes=-1),
        lambda x: x["files"][0].update(rows="2"),
        lambda x: x["files"][0].pop("columns"),
        lambda x: x.update(case_id="../escape"),
        lambda x: x.update(schema_version="1"),
    ],
)
def test_legacy_and_typed_dataset_reject_shared_invalid_inputs(
    manifest_value, mutation
):
    mutation(manifest_value)
    legacy = json.loads((catalog.PACKAGE_ROOT / "schemas/dataset-v1.json").read_text())
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(manifest_value, legacy)
    with pytest.raises(ValidationError):
        contracts.DatasetManifest.model_validate(manifest_value)


@pytest.mark.parametrize(
    "mutation",
    [
        lambda x: x["provenance"].pop("baseline_source_commit"),
        lambda x: x["provenance"].update(classification="external"),
        lambda x: x["provenance"]["runtime_versions"].update(numpy=123),
        lambda x: x["files"].append(copy.deepcopy(x["files"][0])),
        lambda x: x["files"][0].update(path="../escape"),
        lambda x: x["files"][0].update(columns=["duplicate", "duplicate"]),
    ],
)
def test_white_belt_profile_adds_deliberate_semantic_guarantees(
    manifest_value, mutation
):
    mutation(manifest_value)
    # Generic v1 remains frozen; the producer profile is intentionally stricter.
    legacy = json.loads((catalog.PACKAGE_ROOT / "schemas/dataset-v1.json").read_text())
    jsonschema.validate(manifest_value, legacy)
    with pytest.raises(ValidationError):
        contracts.DatasetManifest.model_validate(manifest_value)


@pytest.mark.parametrize(
    "case_id,model", [("dmv", contracts.DMVConfig), ("washnfold", contracts.WashConfig)]
)
def test_configuration_contract_preserves_accepted_configuration(case_id, model):
    raw = yaml.safe_load(
        catalog.source_file(case_id, "config/baseline.yml").read_text()
    )
    value = catalog.generation_config(case_id)
    assert isinstance(value, model)
    assert value.model_dump(mode="json", exclude_unset=True) == raw


@pytest.mark.parametrize(
    "field,value",
    [
        ("replications", 0),
        ("replications", True),
        ("replications", "100"),
        ("calendar_weeks", 51),
    ],
)
def test_invalid_generation_config_is_rejected(field, value):
    raw = yaml.safe_load(
        catalog.source_file("washnfold", "config/baseline.yml").read_text()
    )
    raw[field] = value
    with pytest.raises(ValidationError):
        contracts.WashConfig.model_validate(raw)


@pytest.mark.parametrize(
    "field,value",
    [
        ("rework_probability", 1.1),
        ("duration_cv", -1.0),
        ("employee_capacity", 0),
        ("washer_planned_load_lb", 999.0),
        ("staging_share_of_final_service", float("nan")),
        ("current_wash_setup_low", 3.0),
    ],
)
def test_parameter_bounds_are_checked(field, value):
    raw = catalog.generation_config("washnfold").model_dump()
    raw["parameters"][field] = value
    with pytest.raises(ValidationError):
        contracts.WashConfig.model_validate(raw)


def test_invalid_dmv_chronology_and_ambiguous_scenarios_are_rejected():
    raw = catalog.generation_config("dmv").model_dump()
    raw["before"]["closure"] = [300.0, 240.0]
    with pytest.raises(ValidationError, match="closure"):
        contracts.DMVConfig.model_validate(raw)
    raw = catalog.generation_config("washnfold").model_dump()
    raw["scenarios"][1]["name"] = raw["scenarios"][0]["name"]
    with pytest.raises(ValidationError, match="unique"):
        contracts.WashConfig.model_validate(raw)


def test_invalid_configuration_fails_before_materializing_an_experiment(
    tmp_path, monkeypatch
):
    bad = tmp_path / "bad.yml"
    bad.write_text("days: 0\n")
    original = catalog.source_file
    monkeypatch.setattr(
        catalog,
        "source_file",
        lambda case, name: (
            bad if name == "config/baseline.yml" else original(case, name)
        ),
    )
    output = tmp_path / "new-parent" / "experiment"
    with pytest.raises(catalog.CaseError, match="days"):
        generation.generate("dmv", output=output)
    assert not output.parent.exists()


def test_duplicate_yaml_keys_are_rejected(tmp_path):
    path = tmp_path / "duplicate.yml"
    path.write_text("days: 2\ndays: 3\n")
    with pytest.raises(catalog.CaseError, match="Duplicate"):
        catalog._yaml(path)


def test_schema_exports_are_current_and_validate_the_accepted_serialized_values(
    case_value, manifest_value
):
    directory = catalog.PACKAGE_ROOT / "schemas"
    contracts.export_schemas(directory, check=True)
    for name, value in (
        ("white-belt-case-v1.json", case_value),
        ("white-belt-dataset-v1.json", manifest_value),
        (
            "dmv-config-v1.json",
            yaml.safe_load(
                catalog.source_file("dmv", "config/baseline.yml").read_text()
            ),
        ),
        (
            "washnfold-config-v1.json",
            yaml.safe_load(
                catalog.source_file("washnfold", "config/baseline.yml").read_text()
            ),
        ),
    ):
        jsonschema.validate(value, json.loads((directory / name).read_text()))


def test_raw_pinned_manifest_is_never_rewritten():
    path = catalog.dataset_directory("washnfold") / "manifest.json"
    before = path.read_bytes()
    catalog.manifest_contract("washnfold")
    catalog.check_dataset("washnfold")
    assert path.read_bytes() == before


def test_missing_declared_file_remains_in_the_invalidation_inputs(tmp_path):
    import shutil

    location = tmp_path / "washnfold/1.0.0"
    shutil.copytree(catalog.dataset_directory("washnfold"), location)
    missing = location / "washnfold_event_log.csv"
    missing.unlink()
    assert missing in catalog.dataset_inputs("washnfold", root=tmp_path)


def test_export_configuration_requires_its_reference_scenarios():
    raw = catalog.generation_config("washnfold").model_dump()
    raw["scenarios"] = raw["scenarios"][:1]
    with pytest.raises(ValidationError, match="maintained export requires"):
        contracts.WashConfig.model_validate(raw)


def test_generated_schema_check_rejects_a_stale_export_without_repairing_it(tmp_path):
    contracts.export_schemas(tmp_path)
    path = tmp_path / "white-belt-case-v1.json"
    path.write_text("{}\n")
    with pytest.raises(ValueError, match="stale"):
        contracts.export_schemas(tmp_path, check=True)
    assert path.read_text() == "{}\n"
