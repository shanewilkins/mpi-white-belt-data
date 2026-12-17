import shutil
import subprocess
import sys

import pytest

from mpi_white_belt_data import catalog


def test_discovery_and_verification_do_not_require_a_checkout(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert {item["id"] for item in catalog.list_cases()} == {"dmv", "washnfold"}
    assert catalog.check_dataset("washnfold")["version"] == "1.0.0"
    assert catalog.check_dataset("dmv")["status"] == "model-only"
    assert not list(tmp_path.iterdir())


def test_catalog_import_does_not_import_generation_dependencies():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import mpi_white_belt_data.catalog; assert not {'numpy', 'pandas', 'simpy', 'marimo', 'pandera', 'polars'} & sys.modules.keys()",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("change", ["corrupt", "extra", "missing", "symlink"])
def test_requested_evidence_is_verified_without_fallback(tmp_path, change):
    destination = tmp_path / "washnfold/1.0.0"
    shutil.copytree(catalog.dataset_directory("washnfold"), destination)
    path = destination / "washnfold_event_log.csv"
    if change == "corrupt":
        path.write_bytes(path.read_bytes() + b"\n")
    elif change == "extra":
        (destination / "unreviewed.csv").write_text("value\n1\n")
    elif change == "missing":
        path.unlink()
    else:
        outside = tmp_path / "outside.csv"
        path.rename(outside)
        path.symlink_to(outside)
    with pytest.raises(catalog.CaseError):
        catalog.check_dataset("washnfold", root=tmp_path)


def test_missing_explicit_root_does_not_fall_back_to_bundled_evidence(tmp_path):
    with pytest.raises(catalog.CaseError, match="Missing"):
        catalog.check_dataset("washnfold", root=tmp_path)


def test_dataset_input_fingerprint_covers_sources_docs_and_evidence():
    inputs = catalog.dataset_inputs("washnfold")
    assert all(path.is_file() for path in inputs)
    assert {"simulation.py", "baseline.yml", "scenario.md", "manifest.json"} <= {
        path.name for path in inputs
    }


@pytest.mark.parametrize(
    "name", ["../escape", "/absolute", "a/../b", "a\\b", "C:/file"]
)
def test_unsafe_resource_paths_are_rejected(tmp_path, name):
    with pytest.raises(catalog.CaseError):
        catalog.relative_file(tmp_path, name)
