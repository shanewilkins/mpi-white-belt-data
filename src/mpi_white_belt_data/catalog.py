"""Discover packaged case sources and verify explicitly selected local evidence."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Any

import jsonschema
import yaml

PACKAGE_ROOT = Path(__file__).resolve().parent
CASE_ROOT = PACKAGE_ROOT / "cases"
# Editable installations use the canonical material-first repository folders.
_CHECKOUT = PACKAGE_ROOT.parents[1]
DATA_ROOT = (
    _CHECKOUT / "data"
    if (_CHECKOUT / "pyproject.toml").is_file()
    else PACKAGE_ROOT / "_data"
)
DOCS_ROOT = (
    _CHECKOUT / "docs"
    if (_CHECKOUT / "pyproject.toml").is_file()
    else PACKAGE_ROOT / "_docs"
)
CASE_IDS = ("dmv", "washnfold")


class CaseError(ValueError):
    """A missing, unsafe, or changed course resource."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def relative_file(root: Path, name: str) -> Path:
    pure = PurePosixPath(name)
    if (
        not name
        or "\\" in name
        or ":" in name
        or pure.is_absolute()
        or any(part in {"", ".", ".."} for part in name.split("/"))
    ):
        raise CaseError(f"Unsafe relative path: {name}")
    root = root.resolve()
    candidate = root / name
    if any(p.is_symlink() for p in (candidate, *candidate.parents)):
        raise CaseError(f"Symlink is not a course input: {name}")
    if not candidate.is_file() or not candidate.resolve().is_relative_to(root):
        raise CaseError(f"Missing course input: {candidate}")
    return candidate


def _validate(value: Any, schema: str) -> dict[str, Any]:
    try:
        jsonschema.Draft202012Validator(
            json.loads((PACKAGE_ROOT / "schemas" / schema).read_text())
        ).validate(value)
    except jsonschema.ValidationError as error:
        raise CaseError(f"Invalid {schema}: {error.message}") from error
    return value


def source_file(case_id: str, name: str) -> Path:
    if case_id not in CASE_IDS:
        raise CaseError(f"Unknown White Belt case: {case_id}")
    if name.endswith(".md"):
        return relative_file(DOCS_ROOT / case_id, name)
    return relative_file(CASE_ROOT / case_id, name)


def case_definition(case_id: str) -> dict[str, Any]:
    if case_id not in CASE_IDS:
        raise CaseError(f"Unknown White Belt case: {case_id}")
    value = _validate(
        yaml.safe_load((CASE_ROOT / case_id / "case.yml").read_text()), "case-v1.json"
    )
    if value["id"] != case_id:
        raise CaseError(f"Case identity mismatch: {case_id}")
    for name in value["sources"]:
        source_file(case_id, name)
    return value


def list_cases() -> list[dict[str, Any]]:
    return [case_definition(case_id) for case_id in CASE_IDS]


def dataset_directory(case_id: str, *, root: Path | None = None) -> Path:
    pin = case_definition(case_id)["dataset"]
    if pin is None:
        raise CaseError(f"{case_id} is a model-only case")
    return (DATA_ROOT if root is None else root) / case_id / pin["version"]


def check_dataset(
    case_id: str, *, root: Path | None = None, directory: Path | None = None
) -> dict[str, Any]:
    pin = case_definition(case_id)["dataset"]
    if pin is None:
        return {"case_id": case_id, "files": [], "status": "model-only"}
    location = (
        directory if directory is not None else dataset_directory(case_id, root=root)
    )
    if location.is_symlink():
        raise CaseError(f"Dataset directory is a symlink: {location}")
    path = relative_file(location, "manifest.json")
    if sha256(path) != pin["manifest_sha256"]:
        raise CaseError(f"Dataset manifest checksum mismatch: {case_id}")
    manifest = _validate(json.loads(path.read_text()), "dataset-v1.json")
    if (manifest["case_id"], manifest["version"]) != (case_id, pin["version"]):
        raise CaseError(f"Dataset identity mismatch: {case_id}")
    declared = {"manifest.json"}
    for item in manifest["files"]:
        name = item["path"]
        if name in declared:
            raise CaseError(f"Duplicate dataset file: {name}")
        declared.add(name)
        asset = relative_file(location, name)
        if asset.stat().st_size != item["bytes"] or sha256(asset) != item["sha256"]:
            raise CaseError(f"Dataset file checksum mismatch: {name}")
        if "columns" in item:
            with asset.open(newline="", encoding="utf-8") as stream:
                rows = csv.reader(stream)
                if (
                    next(rows, []) != item["columns"]
                    or sum(1 for _ in rows) != item["rows"]
                ):
                    raise CaseError(f"Dataset table shape mismatch: {name}")
    if {
        str(p.relative_to(location).as_posix())
        for p in location.rglob("*")
        if p.is_file()
    } != declared or any(p.is_symlink() for p in location.rglob("*")):
        raise CaseError(f"Undeclared files or symlinks in dataset: {case_id}")
    return manifest


def dataset_file(case_id: str, filename: str, *, root: Path | None = None) -> Path:
    manifest = check_dataset(case_id, root=root)
    if filename not in {item["path"] for item in manifest["files"]}:
        raise CaseError(f"Undeclared dataset file: {case_id}/{filename}")
    return relative_file(dataset_directory(case_id, root=root), filename)


def dataset_inputs(case_id: str, *, root: Path | None = None) -> tuple[Path, ...]:
    definition = case_definition(case_id)
    inputs = [
        source_file(case_id, "case.yml"),
        *(source_file(case_id, name) for name in definition["sources"]),
    ]
    if definition["dataset"] is not None:
        directory = dataset_directory(case_id, root=root)
        inputs.extend(
            [
                directory / "manifest.json",
                *(
                    p
                    for p in sorted(directory.rglob("*"))
                    if p.is_file() and p.name != "manifest.json"
                ),
            ]
        )
    return tuple(inputs)
