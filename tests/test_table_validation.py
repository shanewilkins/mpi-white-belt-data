from __future__ import annotations

import polars as pl
import pytest

from mpi_white_belt_data import catalog
from mpi_white_belt_data.generation import compare_generation, generate
from mpi_white_belt_data.table_validation import (
    EVENT_FILE,
    ORDER_FILE,
    validate_frames,
    validate_release,
)


@pytest.fixture
def tables():
    root = catalog.dataset_directory("washnfold")
    return pl.read_csv(root / EVENT_FILE, infer_schema_length=None), pl.read_csv(
        root / ORDER_FILE, infer_schema_length=None
    )


def validate(events, orders):
    validate_frames(
        events, orders, parameters=catalog.generation_config("washnfold").parameters
    )


def test_primary_evidence_passes_without_cleaning_legitimate_missing_values(tables):
    events, orders = tables
    before_events = events.clone()
    before_orders = orders.clone()
    assert events["Load ID"].null_count() > 0
    assert events["Notes"].null_count() > 0
    assert "NA" in orders["Promise missed Y/N/NA"].to_list()
    validate(events, orders)
    assert events.equals(before_events) and orders.equals(before_orders)
    assert validate_release() == {"event_records": 330, "orders": 39}


@pytest.mark.parametrize(
    "mutation",
    [
        lambda x: x.drop("Order ID"),
        lambda x: x.with_columns(pl.lit(1).alias("unexpected")),
        lambda x: x.with_columns(pl.lit("bad").alias("P/T (min)")),
        lambda x: x.with_columns(pl.lit(-1.0).alias("P/T (min)")),
        lambda x: x.with_columns(pl.lit(float("nan")).alias("P/T (min)")),
        lambda x: x.with_columns(pl.lit(float("inf")).alias("P/T (min)")),
        lambda x: x.with_columns(pl.lit(None, dtype=pl.String).alias("Order ID")),
        lambda x: x.with_columns(pl.lit("unknown").alias("Activity Name")),
        lambda x: x.with_columns(pl.lit("maybe").alias("Rework Y/N")),
    ],
)
def test_event_schema_rejects_invalid_evidence(tables, mutation):
    events, orders = tables
    with pytest.raises(catalog.CaseError, match="table schema"):
        validate(mutation(events), orders)


@pytest.mark.parametrize(
    "mutation",
    [
        lambda x: pl.concat([x, x.head(1)]),
        lambda x: x.with_columns(pl.lit(-1).alias("Activity records")),
        lambda x: x.with_columns(pl.lit("unknown").alias("Promise missed Y/N/NA")),
        lambda x: x.with_columns(
            pl.lit(None, dtype=pl.String).alias("Promise eligible Y/N")
        ),
    ],
)
def test_order_schema_rejects_invalid_evidence(tables, mutation):
    events, orders = tables
    with pytest.raises(catalog.CaseError, match="table schema"):
        validate(events, mutation(orders))


@pytest.mark.parametrize(
    "mutation,message",
    [
        (
            lambda x: x.with_columns(
                (pl.col("Work End (elapsed min)") + 1).alias("Work End (elapsed min)")
            ),
            "reconciliation",
        ),
        (
            lambda x: x.with_columns(
                (pl.col("Work End (elapsed min)") + 1).alias(
                    "Queue Entry (elapsed min)"
                )
            ),
            "chronology",
        ),
        (
            lambda x: x.with_columns(pl.lit(None, dtype=pl.String).alias("Load ID")),
            "Load ID",
        ),
        (
            lambda x: x.with_columns(pl.lit("WNF-999").alias("Order ID")),
            "identity mismatch",
        ),
    ],
)
def test_event_domain_rules_are_separate_from_table_shape(tables, mutation, message):
    events, orders = tables
    with pytest.raises(catalog.CaseError, match=message):
        validate(mutation(events), orders)


@pytest.mark.parametrize(
    "mutation,message",
    [
        (
            lambda x: x.with_columns(
                (pl.col("Operating L/T (min)") + 1).alias("Operating L/T (min)")
            ),
            "lead-time",
        ),
        (
            lambda x: x.with_columns(
                (pl.col("Total P/T (min)") + 1).alias("Total P/T (min)")
            ),
            "conservation",
        ),
        (
            lambda x: x.with_columns(
                (pl.col("Activity records") + 1).alias("Activity records")
            ),
            "relationship",
        ),
        (
            lambda x: x.with_columns(
                (pl.col("Correction occurrences") + 1).alias("Correction occurrences")
            ),
            "relationship",
        ),
        (
            lambda x: x.with_columns(
                pl.when(pl.col("Promise eligible Y/N") == "Y")
                .then(pl.lit("NA"))
                .otherwise(pl.col("Promise missed Y/N/NA"))
                .alias("Promise missed Y/N/NA")
            ),
            "Promise",
        ),
        (
            lambda x: x.with_columns(
                (pl.col("Total P/T (min)") + 1).alias("Total P/T (min)"),
                (pl.col("Total W/T (min)") - 1).alias("Total W/T (min)"),
            ),
            "Order/event",
        ),
    ],
)
def test_order_domain_rules_reject_inconsistent_claims(tables, mutation, message):
    events, orders = tables
    with pytest.raises(catalog.CaseError, match=message):
        validate(events, mutation(orders))


def test_generation_validates_and_preserves_the_entire_selected_dataset(tmp_path):
    output = generate("washnfold", output=tmp_path / "generated")
    assert compare_generation("washnfold", output)
    with pytest.raises(catalog.CaseError, match="already exists"):
        generate("washnfold", output=output)


def test_invalid_generated_evidence_is_never_exposed(tmp_path, monkeypatch, tables):
    from mpi_white_belt_data.cases.washnfold.model import simulation

    events, orders = tables
    monkeypatch.setattr(simulation, "simulate_experiment", lambda *args: ())

    def export(*args, output_dir, **kwargs):
        events.write_csv(output_dir / EVENT_FILE)
        orders.with_columns(
            (pl.col("Activity records") + 1).alias("Activity records")
        ).write_csv(output_dir / ORDER_FILE)

    monkeypatch.setattr(simulation, "export_experiment", export)
    monkeypatch.setattr(
        simulation,
        "simulate_calendar_year",
        lambda *args: type("Calendar", (), {"to_csv": lambda *args, **kwargs: None})(),
    )
    output = tmp_path / "invalid-release"
    with pytest.raises(catalog.CaseError, match="relationship"):
        generate("washnfold", output=output)
    assert not output.exists()
    assert not list(tmp_path.iterdir())
