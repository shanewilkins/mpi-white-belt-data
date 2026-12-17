"""White Belt resource discovery and explicit experiment generation."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from mpi_white_belt_data.catalog import (
    CaseError,
    check_dataset,
    generation_config,
    list_cases,
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mpi-white-belt-data")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    check = commands.add_parser("check")
    check.add_argument("case_id", choices=("dmv", "washnfold"))
    check.add_argument("--data-root", type=Path)
    validate = commands.add_parser("validate")
    validate.add_argument("case_id", choices=("washnfold",))
    validate.add_argument("--data-root", type=Path)
    generate = commands.add_parser("generate")
    generate.add_argument("case_id", choices=("dmv", "washnfold"))
    generate.add_argument("--output", type=Path, required=True)
    generate.add_argument("--seed", type=int)
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            for definition in list_cases():
                print(f"{definition['id']}: {definition['title']}")
        elif args.command == "validate":
            from mpi_white_belt_data.table_validation import validate_release

            print(validate_release(root=args.data_root))
        elif args.command == "check":
            generation_config(args.case_id)
            manifest = check_dataset(args.case_id, root=args.data_root)
            print(f"Verified {args.case_id}: {len(manifest['files'])} files")
        else:
            from mpi_white_belt_data.generation import generate as run_generation

            print(run_generation(args.case_id, output=args.output, seed=args.seed))
    except ImportError as error:
        extra = "validation" if args.command == "validate" else "generation"
        parser.exit(1, f"This operation requires the {extra} extra: {error}\n")
    except (CaseError, OSError, ValueError) as error:
        parser.exit(1, f"Course operation failed: {error}\n")
    return 0
