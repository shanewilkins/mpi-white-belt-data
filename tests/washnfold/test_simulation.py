from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest

from mpi_white_belt_data.cases.washnfold.model import simulation
from mpi_white_belt_data.catalog import dataset_directory

CASE_DIR = dataset_directory("washnfold")


@pytest.fixture(scope="module")
def experiment() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    return simulation.simulate_experiment(n_replications=100)


def test_scenarios_share_the_same_demand_and_order_attributes(
    experiment: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame],
) -> None:
    events, _, _, _ = experiment
    arrivals = events.loc[events["lifecycle"].eq("arrival")]
    matched_columns = [
        "timestamp_minute",
        "quantity_lb",
        "requires_separate_wash",
        "load_count",
    ]

    for _, run in arrivals.groupby("simulation_run"):
        for column in matched_columns:
            matched = run.pivot(index="case_id", columns="scenario", values=column)
            assert matched.nunique(axis="columns").eq(1).all()

    _, observations, _, _ = experiment
    matched_processing_times = observations.pivot(
        index=["simulation_run", "case_id", "load_id", "activity"],
        columns="scenario",
        values="P/T (min)",
    )
    processing_time_spread = matched_processing_times.max(
        axis="columns"
    ) - matched_processing_times.min(axis="columns")
    assert processing_time_spread.lt(1e-9).all()


def test_learner_durations_are_derived_from_displayed_values(
    experiment: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame],
) -> None:
    _, observations, _, replications = experiment
    representative_run = simulation.select_representative_run(replications)
    representative = observations.loc[
        observations["scenario"].eq("current_batch")
        & observations["simulation_run"].eq(representative_run)
    ]
    learner = simulation.learner_observation_log(representative)

    expected_durations = {
        "P/T (min)": ("Work End (elapsed min)", "Work Start (elapsed min)"),
        "W/T (min)": ("Setup Start (elapsed min)", "Queue Entry (elapsed min)"),
        "S/T (min)": ("Work Start (elapsed min)", "Setup Start (elapsed min)"),
    }
    for metric, (end, start) in expected_durations.items():
        expected = (learner[end] - learner[start]).round(1)
        pd.testing.assert_series_equal(learner[metric], expected, check_names=False)


def test_machine_records_use_load_ids_while_order_records_keep_the_case_id(
    experiment: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame],
) -> None:
    _, observations, _, replications = experiment
    representative_run = simulation.select_representative_run(replications)
    representative = observations.loc[
        observations["scenario"].eq("current_batch")
        & observations["simulation_run"].eq(representative_run)
    ]
    learner = simulation.learner_observation_log(representative)

    machine = learner["Activity Name"].isin({"Wash", "Dry"})
    assert learner.loc[machine, "Load ID"].ne("").all()
    assert learner.loc[~machine, "Load ID"].eq("").all()
    assert learner["Order ID"].ne("").all()

    expected = learner[["Order ID", "Compatible Loads"]].drop_duplicates()
    for activity in ("Wash", "Dry"):
        actual = (
            learner.loc[learner["Activity Name"].eq(activity)]
            .groupby("Order ID")["Load ID"]
            .nunique()
        )
        assert (
            actual.to_dict()
            == expected.set_index("Order ID")["Compatible Loads"].to_dict()
        )


def test_future_state_meets_case_acceptance_criteria(
    experiment: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame],
) -> None:
    _, _, _, replications = experiment
    comparison = replications.pivot(index="simulation_run", columns="scenario")
    current = comparison.xs("current_batch", axis="columns", level="scenario")
    future = comparison.xs("future_pull_5s", axis="columns", level="scenario")

    assert current["policy_violation_rate"].mean() == pytest.approx(0.28, abs=0.02)
    assert future["policy_violation_rate"].mean() <= 0.10
    for metric in [
        "mean_ready_operating_lead_time",
        "p90_ready_operating_lead_time",
        "mean_wait_minutes",
        "mean_control_wait",
        "average_open_order_wip",
    ]:
        assert future[metric].mean() < current[metric].mean()
        assert future[metric].lt(current[metric]).mean() > 0.50

    assert (
        future["orders_ready_by_close"].mean()
        >= current["orders_ready_by_close"].mean()
    )
    assert future["backlog_at_close"].mean() <= current["backlog_at_close"].mean()

    mean_lead = replications.groupby("scenario")[
        "mean_ready_operating_lead_time"
    ].mean()
    pull_gain = mean_lead["current_batch"] - mean_lead["pull_only"]
    notification_gain = mean_lead["pull_only"] - mean_lead["pull_immediate_notify"]
    setup_gain = mean_lead["pull_immediate_notify"] - mean_lead["future_pull_5s"]
    assert pull_gain > notification_gain
    assert pull_gain > setup_gain


def test_littles_law_reconciles_for_consistent_full_run_boundaries(
    experiment: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame],
) -> None:
    _, _, _, replications = experiment

    assert replications["full_run_throughput_per_hour"].to_numpy() == pytest.approx(
        replications["little_law_open_throughput_per_hour"].to_numpy()
    )
    assert replications["full_run_throughput_per_hour"].to_numpy() == pytest.approx(
        replications["little_law_released_throughput_per_hour"].to_numpy()
    )

    pull = replications.loc[replications["scenario"].ne("current_batch")]
    assert pull["average_released_wip"].le(simulation.PARAMS.pull_wip_limit).all()


def test_daily_demand_is_below_physical_bottleneck_capacity(
    experiment: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame],
) -> None:
    _, observations, _, _ = experiment
    capacity = simulation.capacity_summary(observations)

    assert (
        capacity["mean_demand_orders_per_operating_hour"]
        .lt(capacity["bottleneck_capacity_orders_per_hour"])
        .all()
    )


def test_calendar_demand_factor_forms_one_bounded_annual_cycle() -> None:
    factors = [simulation.calendar_demand_factor(week) for week in range(1, 53)]

    assert min(factors) == pytest.approx(0.85)
    assert max(factors) == pytest.approx(1.15)
    assert sum(factors) / len(factors) == pytest.approx(1.0)
    with pytest.raises(ValueError):
        simulation.calendar_demand_factor(0)
    with pytest.raises(ValueError):
        simulation.calendar_demand_factor(53)


def test_standard_export_excludes_full_run_intermediates(
    tmp_path: Path,
    experiment: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame],
) -> None:
    events, observations, orders, replications = experiment

    outputs = simulation.export_experiment(
        events,
        observations,
        orders,
        replications,
        output_dir=tmp_path,
    )

    assert set(outputs) == {
        "washnfold_representative_current_lifecycle_log.csv",
        "washnfold_event_log.csv",
        "washnfold_learner_order_summary.csv",
        "washnfold_representative_activity_summary.csv",
        "washnfold_representative_order_metrics.csv",
        "washnfold_replication_metrics.csv",
        "washnfold_replication_summary.csv",
        "washnfold_paired_scenario_comparison.csv",
        "washnfold_capacity_summary.csv",
        "washnfold_simulation_parameters.csv",
        "washnfold_representative_run.csv",
    }
    assert not list(tmp_path.glob("washnfold_all_*.csv"))
    assert all(path.parent == tmp_path for path in outputs.values())


def test_failed_first_pass_is_not_va_but_remains_in_customer_lead_time() -> None:
    log = pd.read_csv(CASE_DIR / "washnfold_event_log.csv", keep_default_na=False)
    order = simulation.learner_order_summary(log).set_index("Order ID").loc["WNF-003"]
    # Wash and Dry contribute 30.0 and 51.5 elapsed processing minutes.
    # The failed 12.9-minute Fold attempt and 4.1-minute correction are NVA.
    # Notification adds 1.2 VA minutes; staging remains RNVA.
    assert order["VA time (min)"] == pytest.approx(82.7)
    assert order["Total P/T (min)"] == pytest.approx(111.3)
    assert order["Operating L/T (min)"] == pytest.approx(166.3)


def test_final_activities_share_service_and_have_no_intervening_queue(
    experiment,
) -> None:
    events, observations, _, _ = experiment
    keys = ["scenario", "simulation_run", "case_id"]
    stage = observations.loc[
        observations["activity"].eq("Stage for collection")
    ].set_index(keys)
    notify = observations.loc[
        observations["activity"].eq("Send readiness notification")
    ].set_index(keys)
    pd.testing.assert_index_equal(stage.index, notify.index)
    assert stage["work_end"].to_numpy() == pytest.approx(
        notify["queue_enter"].to_numpy()
    )
    assert notify["W/T (min)"].eq(0).all()
    assert notify["S/T (min)"].eq(0).all()
    assert stage["P/T (min)"].to_numpy() == pytest.approx(
        3 * notify["P/T (min)"].to_numpy()
    )
    ready = (
        events.loc[events["lifecycle"].eq("ready_and_notified")]
        .set_index(keys)
        .reindex(notify.index)
    )
    assert ready["timestamp_minute"].to_numpy() == pytest.approx(
        notify["work_end"].to_numpy()
    )


def test_split_final_service_preserves_legacy_demand_and_total_work() -> None:
    # Fixed pre-revision evidence guards the random stream, not just equality
    # between scenarios that might all have changed in the same way.
    specs = simulation.make_order_specs(simulation.BASE_SEED + 91)
    assert len(specs) == 39
    assert round(specs[0].arrival_minute, 1) == 9.1
    assert round(specs[0].quantity_lb, 1) == 20.3
    final = sum(
        specs[0].processing_minutes[name]
        for name in ("Stage for collection", "Send readiness notification")
    )
    assert round(final, 1) == 3.8


def test_published_learner_orders_reconcile_with_occurrence_evidence() -> None:
    events = pd.read_csv(
        CASE_DIR / "washnfold_representative_current_lifecycle_log.csv"
    )
    expected_log = simulation.learner_observation_log(
        simulation.activity_observations(events)
    )
    published_log = pd.read_csv(CASE_DIR / "washnfold_event_log.csv").fillna("")
    pd.testing.assert_frame_equal(expected_log, published_log)
    expected_orders = simulation.learner_order_summary(published_log)
    published_orders = pd.read_csv(
        CASE_DIR / "washnfold_learner_order_summary.csv", keep_default_na=False
    )
    pd.testing.assert_frame_equal(expected_orders, published_orders)
    durations = published_orders[
        ["Total P/T (min)", "Total W/T (min)", "Total S/T (min)"]
    ].sum(axis=1)
    assert durations.to_numpy() == pytest.approx(
        published_orders["Operating L/T (min)"].to_numpy()
    )
    assert published_orders["Correction occurrences"].sum() == 5
    assert len(published_orders) == 39
    eligible = published_orders.loc[published_orders["Promise eligible Y/N"].eq("Y")]
    assert len(eligible) == 21
    assert eligible["Promise missed Y/N/NA"].eq("Y").sum() == 6
    assert eligible["Operating L/T (min)"].sum() == pytest.approx(8899.2)
    assert eligible["Operating L/T (min)"].median() == 424.5
    assert eligible["Operating L/T (min)"].sort_values().iloc[18] == 676.2
    assert published_orders["Operating L/T (min)"].sort_values().iloc[35] == 1057.8
    pd.testing.assert_frame_equal(
        simulation.activity_timing_summary(published_log),
        pd.read_csv(CASE_DIR / "washnfold_representative_activity_summary.csv"),
    )


def test_learner_summary_respects_custom_promise_parameters() -> None:
    learner_log = pd.read_csv(CASE_DIR / "washnfold_event_log.csv").fillna("")
    params = replace(
        simulation.PARAMS, policy_cutoff_minute=10.0, promised_ready_minute=174.3
    )
    orders = simulation.learner_order_summary(learner_log, params)
    eligible = orders.loc[orders["Promise eligible Y/N"].eq("Y")]
    assert eligible["Order ID"].tolist() == ["WNF-001"]
    assert eligible["Promise missed Y/N/NA"].tolist() == ["N"]
    assert (
        orders.loc[orders["Promise eligible Y/N"].eq("N"), "Promise missed Y/N/NA"]
        .eq("NA")
        .all()
    )
