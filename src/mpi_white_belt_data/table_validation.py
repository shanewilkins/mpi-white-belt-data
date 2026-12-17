"""Explicit release validation: table schemas plus named domain reconciliation."""

from __future__ import annotations

from pathlib import Path

import pandera.polars as pa
import polars as pl

from mpi_white_belt_data.catalog import (
    CaseError,
    check_dataset,
    dataset_directory,
    generation_config,
)
from mpi_white_belt_data.contracts import WashConfig, WashParameters

EVENT_FILE = "washnfold_event_log.csv"
ORDER_FILE = "washnfold_learner_order_summary.csv"
TOLERANCE = 1e-8  # Floating-point arithmetic only; not a data-cleaning allowance.


def _number(*, positive: bool = False) -> pa.Column:
    return pa.Column(
        pl.Float64,
        checks=[
            pa.Check.gt(0) if positive else pa.Check.ge(0),
            pa.Check.lt(float("inf")),
        ],
    )


def _count(*, positive: bool = False) -> pa.Column:
    return pa.Column(pl.Int64, checks=pa.Check.gt(0) if positive else pa.Check.ge(0))


EVENT_SCHEMA = pa.DataFrameSchema(
    {
        "Order ID": pa.Column(pl.String, checks=pa.Check.str_matches(r"^WNF-\d+$")),
        "Load ID": pa.Column(
            pl.String, nullable=True, checks=pa.Check.str_matches(r"^L\d+$")
        ),
        "Activity Name": pa.Column(
            pl.String,
            checks=pa.Check.isin(
                [
                    "Drop-off and ticket",
                    "Sort and tag",
                    "Wash",
                    "Dry",
                    "Fold and package",
                    "Fold correction",
                    "Stage for collection",
                    "Send readiness notification",
                ]
            ),
        ),
        "Pass": _count(positive=True),
        "Role / Resource": pa.Column(
            pl.String, checks=pa.Check.isin(["employee", "washer", "dryer"])
        ),
        "Order Weight (lb)": _number(positive=True),
        "Requires separate wash Y/N": pa.Column(
            pl.String, checks=pa.Check.isin(["Y", "N"])
        ),
        "Compatible Loads": _count(positive=True),
        "Queue Entry (elapsed min)": _number(),
        "Setup Start (elapsed min)": _number(),
        "Work Start (elapsed min)": _number(),
        "Work End (elapsed min)": _number(),
        "P/T (min)": _number(),
        "W/T (min)": _number(),
        "S/T (min)": _number(),
        "Rework Y/N": pa.Column(pl.String, checks=pa.Check.isin(["Y", "N"])),
        "Notes": pa.Column(pl.String, nullable=True),
    },
    name="washnfold_event_log_v1",
    strict=True,
    ordered=True,
    coerce=False,
)

ORDER_SCHEMA = pa.DataFrameSchema(
    {
        "Order ID": pa.Column(
            pl.String, checks=pa.Check.str_matches(r"^WNF-\d+$"), unique=True
        ),
        "Arrival (elapsed min)": _number(),
        "Ready and notified (elapsed min)": _number(),
        "Operating L/T (min)": _number(),
        "Total P/T (min)": _number(),
        "Total W/T (min)": _number(),
        "Total S/T (min)": _number(),
        "VA time (min)": _number(),
        "Activity records": _count(positive=True),
        "Correction occurrences": _count(),
        "Compatible Loads": _count(positive=True),
        "Promise eligible Y/N": pa.Column(pl.String, checks=pa.Check.isin(["Y", "N"])),
        "Promise missed Y/N/NA": pa.Column(
            pl.String, checks=pa.Check.isin(["Y", "N", "NA"])
        ),
    },
    name="washnfold_order_summary_v1",
    strict=True,
    ordered=True,
    coerce=False,
)


def _require_rows(frame: pl.DataFrame, invalid: pl.Expr, rule: str) -> None:
    failures = frame.filter(invalid.fill_null(True))
    if failures.height:
        ids = failures["Order ID"].head(5).to_list()
        raise CaseError(
            f"{rule}: {failures.height} invalid rows; Order ID examples: {ids}"
        )


def check_activity_timings(events: pl.DataFrame) -> None:
    q, s, w, e = (
        pl.col(name)
        for name in (
            "Queue Entry (elapsed min)",
            "Setup Start (elapsed min)",
            "Work Start (elapsed min)",
            "Work End (elapsed min)",
        )
    )
    _require_rows(events, (q > s) | (s > w) | (w > e), "Event chronology")
    for duration, expected in (
        ("P/T (min)", e - w),
        ("W/T (min)", s - q),
        ("S/T (min)", w - s),
    ):
        _require_rows(
            events,
            (pl.col(duration) - expected).abs() > TOLERANCE,
            f"Displayed {duration} reconciliation",
        )
    _require_rows(
        events,
        pl.col("Role / Resource").is_in(["washer", "dryer"])
        & pl.col("Load ID").is_null(),
        "Machine record requires Load ID",
    )


def check_order_timings(orders: pl.DataFrame, parameters: WashParameters) -> None:
    arrival = pl.col("Arrival (elapsed min)")
    ready = pl.col("Ready and notified (elapsed min)")
    lead = pl.col("Operating L/T (min)")
    _require_rows(
        orders,
        (ready < arrival) | ((lead - (ready - arrival)).abs() > TOLERANCE),
        "Order lead-time reconciliation",
    )
    _require_rows(
        orders,
        (
            lead
            - (
                pl.col("Total P/T (min)")
                + pl.col("Total W/T (min)")
                + pl.col("Total S/T (min)")
            )
        ).abs()
        > TOLERANCE,
        "Order duration conservation",
    )
    _require_rows(
        orders,
        pl.col("VA time (min)") > pl.col("Total P/T (min)") + TOLERANCE,
        "VA time exceeds processing time",
    )
    eligible = arrival <= parameters.policy_cutoff_minute
    expected_missed = (
        pl.when(~eligible)
        .then(pl.lit("NA"))
        .when(ready > parameters.promised_ready_minute)
        .then(pl.lit("Y"))
        .otherwise(pl.lit("N"))
    )
    _require_rows(
        orders,
        (
            pl.col("Promise eligible Y/N")
            != pl.when(eligible).then(pl.lit("Y")).otherwise(pl.lit("N"))
        )
        | (pl.col("Promise missed Y/N/NA") != expected_missed),
        "Promise eligibility/outcome reconciliation",
    )


def check_order_relationships(events: pl.DataFrame, orders: pl.DataFrame) -> None:
    if set(events["Order ID"].to_list()) != set(orders["Order ID"].to_list()):
        raise CaseError("Event/order identity mismatch: orphan or missing order")
    starts_and_ends = events.group_by("Order ID").agg(
        pl.len().alias("expected_records"),
        (pl.col("Activity Name") == "Fold correction")
        .sum()
        .alias("expected_corrections"),
        pl.col("Compatible Loads").n_unique().alias("load_values"),
        pl.col("Compatible Loads").first().alias("expected_loads"),
        pl.col("Queue Entry (elapsed min)")
        .filter(pl.col("Activity Name") == "Drop-off and ticket")
        .first()
        .alias("expected_arrival"),
        pl.col("Work End (elapsed min)")
        .filter(pl.col("Activity Name") == "Send readiness notification")
        .first()
        .alias("expected_ready"),
        (pl.col("Activity Name") == "Drop-off and ticket").sum().alias("arrivals"),
        (pl.col("Activity Name") == "Send readiness notification")
        .sum()
        .alias("notifications"),
    )
    joined = orders.join(starts_and_ends, on="Order ID", how="left")
    _require_rows(
        joined,
        (pl.col("arrivals") != 1)
        | (pl.col("notifications") != 1)
        | (pl.col("Activity records") != pl.col("expected_records"))
        | (pl.col("Correction occurrences") != pl.col("expected_corrections"))
        | (pl.col("load_values") != 1)
        | (pl.col("Compatible Loads") != pl.col("expected_loads"))
        | (
            (pl.col("Arrival (elapsed min)") - pl.col("expected_arrival")).abs()
            > TOLERANCE
        )
        | (
            (
                pl.col("Ready and notified (elapsed min)") - pl.col("expected_ready")
            ).abs()
            > TOLERANCE
        ),
        "Order/event relationship reconciliation",
    )
    # Machine records describe parallel loads. Reconcile their activity spans,
    # rather than adding parallel machine times as if they were serial work.
    machine = pl.col("Activity Name").is_in(["Wash", "Dry"])
    grouped = events.group_by(["Order ID", "Activity Name", "Pass"]).agg(
        pl.when(machine.first())
        .then(
            pl.col("Work End (elapsed min)").max()
            - pl.col("Work Start (elapsed min)").max()
        )
        .otherwise(pl.col("P/T (min)").sum())
        .alias("pt"),
        pl.when(machine.first())
        .then(
            pl.col("Setup Start (elapsed min)").min()
            - pl.col("Queue Entry (elapsed min)").min()
        )
        .otherwise(pl.col("W/T (min)").sum())
        .alias("wt"),
        pl.when(machine.first())
        .then(
            pl.col("Work Start (elapsed min)").max()
            - pl.col("Setup Start (elapsed min)").min()
        )
        .otherwise(pl.col("S/T (min)").sum())
        .alias("st"),
        pl.col("Rework Y/N").eq("Y").any().alias("rework"),
    )
    va = pl.col("Activity Name").is_in(
        ["Wash", "Dry", "Fold and package", "Send readiness notification"]
    ) & ~pl.col("rework")
    totals = grouped.group_by("Order ID").agg(
        pl.col("pt").sum().round(1).alias("expected_pt"),
        pl.col("wt").sum().round(1).alias("expected_wt"),
        pl.col("st").sum().round(1).alias("expected_st"),
        pl.col("pt").filter(va).sum().round(1).alias("expected_va"),
    )
    joined = orders.join(totals, on="Order ID", how="left")
    for actual, expected in (
        ("Total P/T (min)", "expected_pt"),
        ("Total W/T (min)", "expected_wt"),
        ("Total S/T (min)", "expected_st"),
        ("VA time (min)", "expected_va"),
    ):
        _require_rows(
            joined,
            (pl.col(actual) - pl.col(expected)).abs() > TOLERANCE,
            f"Order/event {actual} reconciliation",
        )


def validate_frames(
    events: pl.DataFrame, orders: pl.DataFrame, *, parameters: WashParameters
) -> None:
    """Validate without coercing, dropping, filling, or modifying evidence."""
    try:
        EVENT_SCHEMA.validate(events, lazy=True)
        ORDER_SCHEMA.validate(orders, lazy=True)
    except (pa.errors.SchemaError, pa.errors.SchemaErrors) as error:
        raise CaseError(f"Wash n' Fold table schema: {error}") from error
    if events.is_empty() or orders.is_empty():
        raise CaseError("Wash n' Fold release tables must not be empty")
    check_activity_timings(events)
    check_order_timings(orders, parameters)
    check_order_relationships(events, orders)


def validate_washnfold_tables(
    directory: Path, *, parameters: WashParameters
) -> dict[str, int]:
    try:
        events = pl.read_csv(directory / EVENT_FILE, infer_schema_length=None)
        orders = pl.read_csv(directory / ORDER_FILE, infer_schema_length=None)
    except pl.exceptions.PolarsError as error:
        raise CaseError(
            f"Cannot parse release tables in {directory}: {error}"
        ) from error
    validate_frames(events, orders, parameters=parameters)
    return {"event_records": events.height, "orders": orders.height}


def validate_release(*, root: Path | None = None) -> dict[str, int]:
    check_dataset("washnfold", root=root)
    config = generation_config("washnfold")
    assert isinstance(config, WashConfig)
    return validate_washnfold_tables(
        dataset_directory("washnfold", root=root), parameters=config.parameters
    )
