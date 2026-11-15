"""Reproducible simulation for the White Belt Wash n' Fold case.

The model is explanatory, not a forecast of a real business.  It preserves a
matched demand and service stream across four scenarios so the effects of
release control, notification batching, and a small 5S setup reduction can be
examined separately.  The current policy completes each serial production
batch through drying before releasing the next batch to washing.
"""

from __future__ import annotations

import argparse
import tempfile
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
import simpy

BASE_SEED = 20260830
CALENDAR_YEAR_SEED = 20270000

ACTIVITIES = (
    "Drop-off and ticket",
    "Sort and tag",
    "Wash",
    "Dry",
    "Fold and package",
    "Stage for collection",
    "Send readiness notification",
)


@dataclass(frozen=True)
class SimulationParameters:
    operating_minutes: float = 690.0  # 7:00 a.m. through 6:30 p.m.
    arrival_window_minutes: float = 240.0  # arrivals through 11:00 a.m.
    mean_interarrival_minutes: float = 6.4
    policy_cutoff_minute: float = 120.0  # in by 9:00 a.m.
    promised_ready_minute: float = 600.0  # ready by 5:00 p.m.
    employee_capacity: int = 2
    washer_capacity: int = 6
    dryer_capacity: int = 6
    folder_capacity: int = 2
    washer_nominal_capacity_lb: float = 30.0
    washer_planned_load_lb: float = 24.0
    requires_separate_wash_probability: float = 0.62
    batch_order_threshold: int = 3
    batch_max_wait_minutes: float = 60.0
    notification_threshold: int = 4
    notification_max_wait_minutes: float = 45.0
    pull_wip_limit: int = 12
    duration_cv: float = 0.14
    rework_probability: float = 0.06
    current_wash_setup_low: float = 1.0
    current_wash_setup_high: float = 2.0
    future_wash_setup_low: float = 0.25
    future_wash_setup_high: float = 0.55
    dry_transfer_minutes_per_load: float = 0.65
    fold_packaging_setup_minutes: float = 0.50
    staging_share_of_final_service: float = 0.75


@dataclass(frozen=True)
class Scenario:
    name: str
    release_policy: Literal["serial_batch", "pull"]
    notification_policy: Literal["batch", "immediate"]
    setup_policy: Literal["shared_jug", "point_of_use"]


SCENARIOS = (
    Scenario("current_batch", "serial_batch", "batch", "shared_jug"),
    Scenario("pull_only", "pull", "batch", "shared_jug"),
    Scenario("pull_immediate_notify", "pull", "immediate", "shared_jug"),
    Scenario("future_pull_5s", "pull", "immediate", "point_of_use"),
)


@dataclass(frozen=True)
class OrderSpec:
    case_id: str
    arrival_minute: float
    quantity_lb: float
    requires_separate_wash: bool
    load_count: int
    processing_minutes: dict[str, float]
    current_wash_setup_minutes: float
    future_wash_setup_minutes: float
    needs_fold_correction: bool
    fold_correction_minutes: float


@dataclass(frozen=True)
class EventRecord:
    case_id: str
    load_id: str
    activity: str
    lifecycle: str
    timestamp_minute: float
    quantity_lb: float
    requires_separate_wash: bool
    load_count: int
    resource: str
    queue_length: int
    scenario: str
    simulation_run: int
    occurrence: int = 1


@dataclass(frozen=True)
class BatchRelease:
    batch_id: int
    size: int


PARAMS = SimulationParameters()


def _lognormal(rng: np.random.Generator, mean_minutes: float, cv: float) -> float:
    sigma = np.sqrt(np.log1p(cv**2))
    mu = np.log(mean_minutes) - sigma**2 / 2
    return float(rng.lognormal(mu, sigma))


def make_order_specs(
    seed: int, params: SimulationParameters = PARAMS
) -> list[OrderSpec]:
    """Generate a demand-and-service stream shared by every scenario."""
    rng = np.random.default_rng(seed)
    specs: list[OrderSpec] = []
    arrival = 0.0
    index = 1

    while True:
        arrival += float(rng.exponential(params.mean_interarrival_minutes))
        if arrival > params.arrival_window_minutes:
            break

        # A median near 20 lb and a long but bounded right tail are plausible for
        # drop-off orders without forcing every order into exactly two loads.
        quantity_lb = float(np.clip(rng.lognormal(np.log(20.0), 0.38), 6.0, 52.0))
        requires_separate = bool(
            rng.random() < params.requires_separate_wash_probability
        )
        weight_loads = int(np.ceil(quantity_lb / params.washer_planned_load_lb))
        load_count = max(weight_loads, 2 if requires_separate else 1)

        processing_minutes = {
            "Drop-off and ticket": _lognormal(rng, 3.0, params.duration_cv),
            "Sort and tag": _lognormal(rng, 5.0, params.duration_cv),
            "Wash": _lognormal(rng, 30.0, params.duration_cv / 2),
            "Dry": _lognormal(rng, 45.0, params.duration_cv / 2),
            "Fold and package": _lognormal(
                rng, 6.0 + 0.52 * quantity_lb, params.duration_cv
            ),
            "Final service": _lognormal(rng, 4.0, params.duration_cv),
        }
        # Refine the former combined activity without changing the random stream
        # or total service requirement. The 3:1 split is a model assumption,
        # not a measurement recovered from the former combined event record.
        final_service = processing_minutes.pop("Final service")
        processing_minutes["Stage for collection"] = (
            final_service * params.staging_share_of_final_service
        )
        processing_minutes["Send readiness notification"] = (
            final_service - processing_minutes["Stage for collection"]
        )

        current_setup = float(
            rng.uniform(params.current_wash_setup_low, params.current_wash_setup_high)
            * load_count
        )
        future_setup = float(
            rng.uniform(params.future_wash_setup_low, params.future_wash_setup_high)
            * load_count
        )
        needs_correction = bool(rng.random() < params.rework_probability)
        correction_minutes = _lognormal(
            rng,
            max(3.0, processing_minutes["Fold and package"] * 0.35),
            params.duration_cv,
        )

        specs.append(
            OrderSpec(
                case_id=f"WNF-{index:03d}",
                arrival_minute=arrival,
                quantity_lb=quantity_lb,
                requires_separate_wash=requires_separate,
                load_count=load_count,
                processing_minutes=processing_minutes,
                current_wash_setup_minutes=current_setup,
                future_wash_setup_minutes=future_setup,
                needs_fold_correction=needs_correction,
                fold_correction_minutes=correction_minutes,
            )
        )
        index += 1

    return specs


class BatchGate:
    """Release a FIFO group at a threshold or when its oldest order times out."""

    def __init__(self, env: simpy.Environment, threshold: int, max_wait: float):
        self.env = env
        self.threshold = threshold
        self.max_wait = max_wait
        self.pending: list[tuple[OrderSpec, simpy.Event]] = []

    def request(self, order: OrderSpec) -> simpy.Event:
        release = self.env.event()
        self.pending.append((order, release))
        if len(self.pending) == 1:
            self.env.process(self._timeout(release))
        if len(self.pending) >= self.threshold:
            self._release(self.threshold)
        return release

    def _release(self, count: int) -> None:
        group = self.pending[:count]
        self.pending = self.pending[count:]
        for _, release in group:
            if not release.triggered:
                release.succeed(len(group))
        if self.pending:
            self.env.process(self._timeout(self.pending[0][1]))

    def _timeout(self, oldest_release: simpy.Event):
        yield self.env.timeout(self.max_wait)
        if not oldest_release.triggered:
            self._release(len(self.pending))


class SerialBatchGate:
    """Release one FIFO production batch after the prior batch is complete."""

    def __init__(self, env: simpy.Environment, threshold: int, max_wait: float):
        self.env = env
        self.threshold = threshold
        self.max_wait = max_wait
        self.pending: list[tuple[OrderSpec, simpy.Event, float]] = []
        self.active_batch_id: int | None = None
        self.active_batch_remaining = 0
        self.next_batch_id = 1

    def request(self, order: OrderSpec) -> simpy.Event:
        release = self.env.event()
        self.pending.append((order, release, float(self.env.now)))
        if len(self.pending) == 1:
            self.env.process(self._timeout(release))
        self._try_release()
        return release

    def complete(self, batch_id: int) -> None:
        if batch_id != self.active_batch_id:
            raise RuntimeError(f"production batch {batch_id} is not active")
        self.active_batch_remaining -= 1
        if self.active_batch_remaining == 0:
            self.active_batch_id = None
            self._try_release()

    def _try_release(self) -> None:
        if self.active_batch_id is not None or not self.pending:
            return
        oldest_wait = float(self.env.now) - self.pending[0][2]
        if len(self.pending) >= self.threshold:
            count = self.threshold
        elif oldest_wait >= self.max_wait:
            count = len(self.pending)
        else:
            return

        group = self.pending[:count]
        self.pending = self.pending[count:]
        batch = BatchRelease(self.next_batch_id, len(group))
        self.next_batch_id += 1
        self.active_batch_id = batch.batch_id
        self.active_batch_remaining = batch.size
        for _, release, _ in group:
            release.succeed(batch)
        if self.pending:
            self.env.process(self._timeout(self.pending[0][1]))

    def _timeout(self, oldest_release: simpy.Event):
        yield self.env.timeout(self.max_wait)
        if not oldest_release.triggered:
            self._try_release()


class LaundryShop:
    def __init__(
        self,
        env: simpy.Environment,
        scenario: Scenario,
        params: SimulationParameters,
        run_id: int,
    ) -> None:
        self.env = env
        self.scenario = scenario
        self.params = params
        self.run_id = run_id
        self.events: list[EventRecord] = []
        self.employee = simpy.Resource(env, params.employee_capacity)
        self.washers = simpy.Container(
            env, capacity=params.washer_capacity, init=params.washer_capacity
        )
        self.dryers = simpy.Container(
            env, capacity=params.dryer_capacity, init=params.dryer_capacity
        )
        self.folding_tables = simpy.Resource(env, params.folder_capacity)
        self.pull_slots = simpy.Container(
            env, capacity=params.pull_wip_limit, init=params.pull_wip_limit
        )
        self.wash_gate = SerialBatchGate(
            env, params.batch_order_threshold, params.batch_max_wait_minutes
        )
        self.notification_gate = BatchGate(
            env, params.notification_threshold, params.notification_max_wait_minutes
        )

    def log(
        self,
        order: OrderSpec,
        activity: str,
        lifecycle: str,
        resource: str,
        queue_length: int = 0,
        occurrence: int = 1,
        load_id: str = "",
    ) -> None:
        self.events.append(
            EventRecord(
                case_id=order.case_id,
                load_id=load_id,
                activity=activity,
                lifecycle=lifecycle,
                timestamp_minute=float(self.env.now),
                quantity_lb=order.quantity_lb,
                requires_separate_wash=order.requires_separate_wash,
                load_count=order.load_count,
                resource=resource,
                queue_length=queue_length,
                scenario=self.scenario.name,
                simulation_run=self.run_id,
                occurrence=occurrence,
            )
        )

    def manual_activity(
        self,
        order: OrderSpec,
        activity: str,
        processing_minutes: float,
        *,
        setup_minutes: float = 0.0,
        folding_table: bool = False,
        queue_already_logged: bool = False,
        occurrence: int = 1,
    ):
        if not queue_already_logged:
            self.log(
                order, activity, "queue_enter", "employee", len(self.employee.queue)
            )
        employee_request = self.employee.request()
        table_request = self.folding_tables.request() if folding_table else None
        requests = [employee_request] + ([table_request] if table_request else [])
        yield self.env.all_of(requests)
        self.log(
            order,
            activity,
            "setup_start",
            "employee",
            len(self.employee.queue),
            occurrence,
        )
        if setup_minutes:
            yield self.env.timeout(setup_minutes)
        self.log(order, activity, "work_start", "employee", occurrence=occurrence)
        yield self.env.timeout(processing_minutes)
        self.log(order, activity, "work_end", "employee", occurrence=occurrence)
        self.employee.release(employee_request)
        if table_request is not None:
            self.folding_tables.release(table_request)

    def machine_activity(
        self,
        order: OrderSpec,
        activity: Literal["Wash", "Dry"],
        processing_minutes: float,
        setup_minutes: float,
        *,
        queue_already_logged: bool = False,
    ):
        machines = self.washers if activity == "Wash" else self.dryers
        resource_name = "washer" if activity == "Wash" else "dryer"
        load_ids = [f"L{index}" for index in range(1, order.load_count + 1)]
        if not queue_already_logged:
            for load_id in load_ids:
                self.log(
                    order,
                    activity,
                    "queue_enter",
                    resource_name,
                    len(machines.get_queue),
                    load_id=load_id,
                )
        machine_request = machines.get(order.load_count)
        yield machine_request
        employee_request = self.employee.request()
        yield employee_request
        setup_per_load = setup_minutes / order.load_count
        completions: list[simpy.Process] = []
        for load_id in load_ids:
            self.log(
                order,
                activity,
                "setup_start",
                resource_name,
                len(machines.get_queue),
                load_id=load_id,
            )
            yield self.env.timeout(setup_per_load)
            self.log(
                order,
                activity,
                "work_start",
                resource_name,
                load_id=load_id,
            )
            completions.append(
                self.env.process(
                    self._finish_machine_load(
                        order,
                        activity,
                        resource_name,
                        load_id,
                        processing_minutes,
                    )
                )
            )
        self.employee.release(employee_request)
        yield self.env.all_of(completions)
        yield machines.put(order.load_count)

    def _finish_machine_load(
        self,
        order: OrderSpec,
        activity: Literal["Wash", "Dry"],
        resource_name: str,
        load_id: str,
        processing_minutes: float,
    ):
        yield self.env.timeout(processing_minutes)
        self.log(
            order,
            activity,
            "work_end",
            resource_name,
            load_id=load_id,
        )


def order_flow(shop: LaundryShop, order: OrderSpec):
    shop.log(order, "Order", "arrival", "customer")

    yield shop.env.process(
        shop.manual_activity(
            order,
            "Drop-off and ticket",
            order.processing_minutes["Drop-off and ticket"],
        )
    )
    yield shop.env.process(
        shop.manual_activity(
            order, "Sort and tag", order.processing_minutes["Sort and tag"]
        )
    )

    for load_index in range(1, order.load_count + 1):
        shop.log(
            order,
            "Wash",
            "queue_enter",
            "washer",
            len(shop.washers.get_queue),
            load_id=f"L{load_index}",
        )
    production_batch_id: int | None = None
    if shop.scenario.release_policy == "serial_batch":
        shop.log(order, "Wash release control", "queue_enter", "batch_gate")
        batch_release = yield shop.wash_gate.request(order)
        production_batch_id = batch_release.batch_id
        shop.log(order, "Wash release control", "release", "batch_gate")
    else:
        shop.log(order, "Wash release control", "queue_enter", "wip_limit")
        yield shop.pull_slots.get(1)
        shop.log(order, "Wash release control", "release", "wip_limit")
    shop.log(order, "Order", "production_release", "control")

    wash_setup = (
        order.current_wash_setup_minutes
        if shop.scenario.setup_policy == "shared_jug"
        else order.future_wash_setup_minutes
    )
    yield shop.env.process(
        shop.machine_activity(
            order,
            "Wash",
            order.processing_minutes["Wash"],
            wash_setup,
            queue_already_logged=True,
        )
    )
    yield shop.env.process(
        shop.machine_activity(
            order,
            "Dry",
            order.processing_minutes["Dry"],
            shop.params.dry_transfer_minutes_per_load * order.load_count,
        )
    )
    # The current-state crew treats wash-and-dry as one serial production
    # batch.  Washers may therefore sit idle while the batch finishes drying.
    if production_batch_id is not None:
        shop.wash_gate.complete(production_batch_id)
    yield shop.env.process(
        shop.manual_activity(
            order,
            "Fold and package",
            order.processing_minutes["Fold and package"],
            setup_minutes=shop.params.fold_packaging_setup_minutes,
            folding_table=True,
        )
    )

    if order.needs_fold_correction:
        yield shop.env.process(
            shop.manual_activity(
                order,
                "Fold correction",
                order.fold_correction_minutes,
                folding_table=True,
            )
        )

    shop.log(order, "Order", "production_complete", "control")
    if production_batch_id is None:
        yield shop.pull_slots.put(1)

    shop.log(
        order,
        "Stage for collection",
        "queue_enter",
        "employee",
        len(shop.employee.queue),
    )
    if shop.scenario.notification_policy == "batch":
        shop.log(order, "Notification release control", "queue_enter", "batch_gate")
        yield shop.notification_gate.request(order)
        shop.log(order, "Notification release control", "release", "batch_gate")
    # Keep the same employee throughout both activities. Releasing and requesting
    # again would introduce a new scheduling policy, rather than finer logging.
    with shop.employee.request() as employee_request:
        yield employee_request
        final_start = float(shop.env.now)
        for index, activity in enumerate(
            ("Stage for collection", "Send readiness notification")
        ):
            if index:
                shop.log(order, activity, "queue_enter", "employee")
            shop.log(order, activity, "setup_start", "employee")
            shop.log(order, activity, "work_start", "employee")
            if index == 0:
                duration = order.processing_minutes[activity]
            else:
                # Target the original combined finish to avoid accumulated
                # floating-point drift at simultaneous resource releases.
                duration = (
                    final_start
                    + sum(
                        order.processing_minutes[name]
                        for name in (
                            "Stage for collection",
                            "Send readiness notification",
                        )
                    )
                    - shop.env.now
                )
            yield shop.env.timeout(duration)
            shop.log(order, activity, "work_end", "employee")
    shop.log(order, "Order", "ready_and_notified", "customer")


def arrival_process(shop: LaundryShop, specs: list[OrderSpec]):
    for order in specs:
        yield shop.env.timeout(max(0.0, order.arrival_minute - shop.env.now))
        shop.env.process(order_flow(shop, order))


def run_simulation(
    scenario: Scenario,
    seed: int,
    params: SimulationParameters = PARAMS,
    run_id: int = 1,
) -> tuple[pd.DataFrame, dict[str, object]]:
    specs = make_order_specs(seed, params)
    env = simpy.Environment()
    shop = LaundryShop(env, scenario, params, run_id)
    env.process(arrival_process(shop, specs))
    env.run()
    events = pd.DataFrame(asdict(record) for record in shop.events)
    return events, {
        "scenario": scenario.name,
        "simulation_run": run_id,
        "seed": seed,
        "orders_arrived": len(specs),
        "events_recorded": len(events),
        "simulation_minutes": env.now,
    }


def activity_observations(events: pd.DataFrame) -> pd.DataFrame:
    """Return one auditable row per order- or load-level activity record."""
    lifecycle = events.loc[
        events["lifecycle"].isin(
            ["queue_enter", "setup_start", "work_start", "work_end"]
        )
        & events["activity"].isin((*ACTIVITIES, "Fold correction"))
    ].copy()
    # CSV readers commonly interpret blank load IDs on order-level records as
    # missing values. Restore the empty child identifier before pivoting so
    # those records are not discarded from the index.
    lifecycle["load_id"] = lifecycle["load_id"].fillna("")
    index = [
        "scenario",
        "simulation_run",
        "case_id",
        "load_id",
        "activity",
        "occurrence",
        "quantity_lb",
        "requires_separate_wash",
        "load_count",
        "resource",
    ]
    wide = (
        lifecycle.pivot_table(
            index=index,
            columns="lifecycle",
            values="timestamp_minute",
            aggfunc="first",
        )
        .dropna(subset=["queue_enter", "setup_start", "work_start", "work_end"])
        .reset_index()
    )
    wide["P/T (min)"] = wide["work_end"] - wide["work_start"]
    wide["W/T (min)"] = wide["setup_start"] - wide["queue_enter"]
    wide["S/T (min)"] = wide["work_start"] - wide["setup_start"]
    wide["Rework Y/N"] = np.where(wide["activity"].eq("Fold correction"), "Y", "N")
    return wide


def _order_lifecycle(events: pd.DataFrame) -> pd.DataFrame:
    order_events = events.loc[events["activity"].eq("Order")]
    return order_events.pivot_table(
        index=["scenario", "simulation_run", "case_id"],
        columns="lifecycle",
        values="timestamp_minute",
        aggfunc="first",
    ).reset_index()


def _control_waits(events: pd.DataFrame) -> pd.DataFrame:
    controls = events.loc[
        events["activity"].isin(
            ["Wash release control", "Notification release control"]
        )
    ]
    if controls.empty:
        return pd.DataFrame(
            columns=["scenario", "simulation_run", "case_id", "control_wait"]
        )
    wide = controls.pivot_table(
        index=["scenario", "simulation_run", "case_id", "activity"],
        columns="lifecycle",
        values="timestamp_minute",
        aggfunc="first",
    ).reset_index()
    wide["wait"] = wide["release"] - wide["queue_enter"]
    return (
        wide.groupby(["scenario", "simulation_run", "case_id"], as_index=False)["wait"]
        .sum()
        .rename(columns={"wait": "control_wait"})
    )


def order_metrics(
    events: pd.DataFrame, params: SimulationParameters = PARAMS
) -> pd.DataFrame:
    lifecycle = _order_lifecycle(events)
    observations = activity_observations(events)
    machine = observations["activity"].isin({"Wash", "Dry"})
    ordinary = observations.loc[~machine]
    machine_order = (
        observations.loc[machine]
        .groupby(
            ["scenario", "simulation_run", "case_id", "activity", "occurrence"],
            as_index=False,
        )
        .agg(
            queue_enter=("queue_enter", "min"),
            setup_start=("setup_start", "min"),
            work_start=("work_start", "max"),
            work_end=("work_end", "max"),
        )
    )
    machine_order["P/T (min)"] = machine_order["work_end"] - machine_order["work_start"]
    machine_order["W/T (min)"] = (
        machine_order["setup_start"] - machine_order["queue_enter"]
    )
    machine_order["S/T (min)"] = (
        machine_order["work_start"] - machine_order["setup_start"]
    )
    collapsed = pd.concat(
        [
            ordinary[
                [
                    "scenario",
                    "simulation_run",
                    "case_id",
                    "P/T (min)",
                    "W/T (min)",
                    "S/T (min)",
                    "Rework Y/N",
                ]
            ],
            machine_order.assign(**{"Rework Y/N": "N"})[
                [
                    "scenario",
                    "simulation_run",
                    "case_id",
                    "P/T (min)",
                    "W/T (min)",
                    "S/T (min)",
                    "Rework Y/N",
                ]
            ],
        ],
        ignore_index=True,
    )
    sums = collapsed.groupby(
        ["scenario", "simulation_run", "case_id"], as_index=False
    ).agg(
        processing_minutes=("P/T (min)", "sum"),
        wait_minutes=("W/T (min)", "sum"),
        setup_minutes=("S/T (min)", "sum"),
        rework_occurrences=("Rework Y/N", lambda values: values.eq("Y").sum()),
    )
    context = events.loc[events["activity"].eq("Order")][
        [
            "scenario",
            "simulation_run",
            "case_id",
            "quantity_lb",
            "requires_separate_wash",
            "load_count",
        ]
    ].drop_duplicates()
    metrics = lifecycle.merge(sums, on=["scenario", "simulation_run", "case_id"])
    metrics = metrics.merge(context, on=["scenario", "simulation_run", "case_id"])
    metrics = metrics.merge(
        _control_waits(events),
        on=["scenario", "simulation_run", "case_id"],
        how="left",
    )
    metrics["control_wait"] = metrics["control_wait"].fillna(0.0)
    metrics["ready_operating_lead_time"] = (
        metrics["ready_and_notified"] - metrics["arrival"]
    )
    metrics["production_operating_lead_time"] = (
        metrics["production_complete"] - metrics["production_release"]
    )
    metrics["policy_eligible"] = metrics["arrival"].le(params.policy_cutoff_minute)
    metrics["policy_violation"] = metrics["policy_eligible"] & metrics[
        "ready_and_notified"
    ].gt(params.promised_ready_minute)
    metrics["ready_by_close"] = metrics["ready_and_notified"].le(
        params.operating_minutes
    )
    return metrics


def _average_wip(
    metrics: pd.DataFrame, start_column: str, end_column: str, horizon: float
) -> float:
    start = metrics[start_column].clip(lower=0.0, upper=horizon)
    end = metrics[end_column].clip(lower=0.0, upper=horizon)
    return float((end - start).clip(lower=0.0).sum() / horizon)


def replication_metrics(
    order_frame: pd.DataFrame, params: SimulationParameters = PARAMS
) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for key, group in order_frame.groupby(["scenario", "simulation_run"], sort=False):
        # Two grouping columns produce a tuple; pandas also types scalar keys.
        assert isinstance(key, tuple)
        scenario, run_id = key
        eligible = group.loc[group["policy_eligible"]]
        full_run_horizon = float(group["ready_and_notified"].max())
        full_run_throughput = len(group) / full_run_horizon
        full_run_open_wip = _average_wip(
            group, "arrival", "ready_and_notified", full_run_horizon
        )
        full_run_released_wip = _average_wip(
            group,
            "production_release",
            "production_complete",
            full_run_horizon,
        )
        rows.append(
            {
                "scenario": scenario,
                "simulation_run": run_id,
                "orders_arrived": len(group),
                "orders_policy_eligible": len(eligible),
                "orders_ready_by_close": int(group["ready_by_close"].sum()),
                "backlog_at_close": int((~group["ready_by_close"]).sum()),
                "throughput_by_close_per_hour": group["ready_by_close"].sum()
                / (params.operating_minutes / 60),
                "policy_violations": int(eligible["policy_violation"].sum()),
                "policy_violation_rate": eligible["policy_violation"].mean(),
                "mean_ready_operating_lead_time": group[
                    "ready_operating_lead_time"
                ].mean(),
                "mean_production_operating_lead_time": group[
                    "production_operating_lead_time"
                ].mean(),
                "median_ready_operating_lead_time": group[
                    "ready_operating_lead_time"
                ].median(),
                "p90_ready_operating_lead_time": group[
                    "ready_operating_lead_time"
                ].quantile(0.90),
                "mean_wait_minutes": group["wait_minutes"].mean(),
                "mean_control_wait": group["control_wait"].mean(),
                "mean_processing_minutes": group["processing_minutes"].mean(),
                "mean_setup_minutes": group["setup_minutes"].mean(),
                "average_open_order_wip": _average_wip(
                    group,
                    "arrival",
                    "ready_and_notified",
                    params.operating_minutes,
                ),
                "average_released_wip": _average_wip(
                    group,
                    "production_release",
                    "production_complete",
                    params.operating_minutes,
                ),
                "full_run_horizon_minutes": full_run_horizon,
                "full_run_throughput_per_hour": full_run_throughput * 60,
                "full_run_average_open_order_wip": full_run_open_wip,
                "little_law_open_throughput_per_hour": (
                    full_run_open_wip / group["ready_operating_lead_time"].mean() * 60
                ),
                "full_run_average_released_wip": full_run_released_wip,
                "little_law_released_throughput_per_hour": (
                    full_run_released_wip
                    / group["production_operating_lead_time"].mean()
                    * 60
                ),
            }
        )
    return pd.DataFrame(rows)


def capacity_summary(
    observations: pd.DataFrame, params: SimulationParameters = PARAMS
) -> pd.DataFrame:
    """Estimate demand and resource capacity from matched simulated work content."""
    rows: list[dict[str, object]] = []
    manual_activities = {
        "Drop-off and ticket",
        "Sort and tag",
        "Fold and package",
        "Fold correction",
        "Stage for collection",
        "Send readiness notification",
    }
    observed_scenarios = list(observations["scenario"].drop_duplicates())
    scenario_order = [
        item.name for item in SCENARIOS if item.name in observed_scenarios
    ] + [
        name
        for name in observed_scenarios
        if name not in {item.name for item in SCENARIOS}
    ]
    for scenario in scenario_order:
        group = observations.loc[observations["scenario"].eq(scenario)]
        order_keys = ["simulation_run", "case_id"]
        order_count = len(group[order_keys].drop_duplicates())
        run_count = group["simulation_run"].nunique()
        orders_per_day = order_count / run_count

        employee_minutes = (
            group["S/T (min)"].sum()
            + group.loc[group["activity"].isin(manual_activities), "P/T (min)"].sum()
        )
        wash = group.loc[group["activity"].eq("Wash")]
        washer_position_minutes = (wash["P/T (min)"] + wash["S/T (min)"]).sum()
        dry = group.loc[group["activity"].eq("Dry")]
        dryer_position_minutes = (dry["P/T (min)"] + dry["S/T (min)"]).sum()
        fold = group.loc[
            group["activity"].isin({"Fold and package", "Fold correction"})
        ]
        folding_table_minutes = (fold["P/T (min)"] + fold["S/T (min)"]).sum()

        capacities = {
            "employee_capacity_orders_per_hour": (
                params.employee_capacity * 60 / (employee_minutes / order_count)
            ),
            "washer_capacity_orders_per_hour": (
                params.washer_capacity * 60 / (washer_position_minutes / order_count)
            ),
            "dryer_capacity_orders_per_hour": (
                params.dryer_capacity * 60 / (dryer_position_minutes / order_count)
            ),
            "folding_capacity_orders_per_hour": (
                params.folder_capacity * 60 / (folding_table_minutes / order_count)
            ),
        }
        rows.append(
            {
                "scenario": scenario,
                "mean_orders_per_day": orders_per_day,
                "mean_demand_orders_per_operating_hour": orders_per_day
                / (params.operating_minutes / 60),
                **capacities,
                "bottleneck_capacity_orders_per_hour": min(capacities.values()),
            }
        )
    return pd.DataFrame(rows)


def validate_events(events: pd.DataFrame) -> None:
    """Raise AssertionError when the event log violates core model invariants."""
    observations = activity_observations(events)
    assert not observations.empty
    assert (observations[["P/T (min)", "W/T (min)", "S/T (min)"]] >= -1e-9).all().all()

    lifecycle = _order_lifecycle(events)
    assert (
        lifecycle[
            [
                "arrival",
                "production_release",
                "production_complete",
                "ready_and_notified",
            ]
        ]
        .notna()
        .all()
        .all()
    )
    assert lifecycle["arrival"].le(lifecycle["production_release"]).all()
    assert lifecycle["production_release"].le(lifecycle["production_complete"]).all()
    assert lifecycle["production_complete"].le(lifecycle["ready_and_notified"]).all()

    order_counts = (
        events.loc[events["activity"].eq("Order")]
        .groupby(["scenario", "simulation_run", "lifecycle"])
        .size()
        .unstack("lifecycle")
    )
    assert order_counts["arrival"].eq(order_counts["ready_and_notified"]).all()


def simulate_experiment(
    n_replications: int = 100,
    params: SimulationParameters = PARAMS,
    scenarios: tuple[Scenario, ...] = SCENARIOS,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    event_frames: list[pd.DataFrame] = []
    metadata_rows: list[dict[str, object]] = []
    for run_id in range(1, n_replications + 1):
        seed = BASE_SEED + run_id
        for scenario in scenarios:
            events, metadata = run_simulation(scenario, seed, params, run_id)
            event_frames.append(events)
            metadata_rows.append(metadata)
    events = pd.concat(event_frames, ignore_index=True)
    validate_events(events)
    observations = activity_observations(events)
    orders = order_metrics(events, params)
    replications = replication_metrics(orders, params)
    metadata = pd.DataFrame(metadata_rows).drop(columns="orders_arrived")
    return (
        events,
        observations,
        orders,
        metadata.merge(replications, on=["scenario", "simulation_run"]),
    )


def calendar_demand_factor(calendar_week: int) -> float:
    """Return a modest illustrative annual demand cycle for one Friday.

    The factor is an explanatory modeling assumption rather than a calibration
    to an observed laundry.  Matching every weekly stream across scenarios
    preserves the comparison while exposing the policies to both quieter and
    busier parts of the same simulated year.
    """
    if not 1 <= calendar_week <= 52:
        raise ValueError("calendar_week must be between 1 and 52")
    return float(1.0 + 0.15 * np.cos(2 * np.pi * (calendar_week - 1) / 52))


def simulate_calendar_year(
    params: SimulationParameters = PARAMS,
    scenarios: tuple[Scenario, ...] = SCENARIOS,
) -> pd.DataFrame:
    """Simulate 52 Friday demand streams under every matched scenario."""
    event_frames: list[pd.DataFrame] = []
    metadata_rows: list[dict[str, object]] = []
    for calendar_week in range(1, 53):
        demand_factor = calendar_demand_factor(calendar_week)
        weekly_params = replace(
            params,
            mean_interarrival_minutes=params.mean_interarrival_minutes / demand_factor,
        )
        seed = CALENDAR_YEAR_SEED + calendar_week
        for scenario in scenarios:
            events, metadata = run_simulation(
                scenario,
                seed,
                weekly_params,
                calendar_week,
            )
            event_frames.append(events)
            metadata_rows.append(
                {
                    **metadata,
                    "calendar_week": calendar_week,
                    "seasonal_demand_factor": demand_factor,
                }
            )
    events = pd.concat(event_frames, ignore_index=True)
    validate_events(events)
    orders = order_metrics(events, params)
    replications = replication_metrics(orders, params)
    metadata = pd.DataFrame(metadata_rows).drop(columns="orders_arrived")
    return metadata.merge(replications, on=["scenario", "simulation_run"])


def select_representative_run(replications: pd.DataFrame) -> int:
    """Choose the current run nearest its multivariate median.

    Only current-state metrics enter this rule.  No future-state result can
    influence which Friday becomes the learner-facing observation window.
    """
    current = replications.loc[replications["scenario"].eq("current_batch")].copy()
    columns = [
        "policy_violation_rate",
        "mean_ready_operating_lead_time",
        "p90_ready_operating_lead_time",
        "mean_wait_minutes",
        "average_open_order_wip",
        "backlog_at_close",
    ]
    distance = pd.Series(0.0, index=current.index)
    for column in columns:
        median = current[column].median()
        scale = current[column].quantile(0.75) - current[column].quantile(0.25)
        if not np.isfinite(scale) or scale <= 0:
            scale = current[column].std(ddof=1)
        if not np.isfinite(scale) or scale <= 0:
            scale = 1.0
        distance += ((current[column] - median) / scale) ** 2
    return int(current.loc[distance.idxmin(), "simulation_run"])


def summarize_replications(replications: pd.DataFrame) -> pd.DataFrame:
    metric_columns = [
        column
        for column in replications.select_dtypes(include="number").columns
        if column not in {"simulation_run", "seed"}
    ]
    rows: list[dict[str, object]] = []
    for scenario, group in replications.groupby("scenario", sort=False):
        for metric in metric_columns:
            values = group[metric].dropna()
            margin = 1.96 * values.std(ddof=1) / np.sqrt(len(values))
            rows.append(
                {
                    "scenario": scenario,
                    "metric": metric,
                    "mean": values.mean(),
                    "ci95_low": values.mean() - margin,
                    "ci95_high": values.mean() + margin,
                }
            )
    return pd.DataFrame(rows)


def paired_comparison(replications: pd.DataFrame) -> pd.DataFrame:
    metrics = [
        "policy_violation_rate",
        "mean_ready_operating_lead_time",
        "mean_production_operating_lead_time",
        "p90_ready_operating_lead_time",
        "mean_wait_minutes",
        "mean_control_wait",
        "mean_setup_minutes",
        "average_open_order_wip",
        "average_released_wip",
        "orders_ready_by_close",
        "backlog_at_close",
    ]
    rows: list[dict[str, object]] = []
    for scenario in [item.name for item in SCENARIOS[1:]]:
        for metric in metrics:
            paired = replications.loc[
                replications["scenario"].isin(["current_batch", scenario])
            ].pivot(index="simulation_run", columns="scenario", values=metric)
            difference = paired[scenario] - paired["current_batch"]
            denominator = paired["current_batch"].replace(0, np.nan)
            rows.append(
                {
                    "comparison": f"{scenario} minus current_batch",
                    "metric": metric,
                    "current_mean": paired["current_batch"].mean(),
                    "scenario_mean": paired[scenario].mean(),
                    "mean_difference": difference.mean(),
                    "mean_percent_change": (difference / denominator * 100).mean(),
                    "replications_lower_pct": difference.lt(0).mean() * 100,
                    "replications_higher_pct": difference.gt(0).mean() * 100,
                }
            )
    return pd.DataFrame(rows)


def learner_observation_log(observations: pd.DataFrame) -> pd.DataFrame:
    """Build the learner table, deriving durations from displayed timestamps."""
    activity_order = {
        name: index for index, name in enumerate((*ACTIVITIES, "Fold correction"))
    }
    learner = observations.copy()
    learner["activity_order"] = learner["activity"].map(activity_order)
    learner = learner.sort_values(
        ["case_id", "activity_order", "load_id", "occurrence"]
    )
    learner["Requires separate wash Y/N"] = np.where(
        learner["requires_separate_wash"], "Y", "N"
    )
    correction_cases = set(
        learner.loc[learner["activity"].eq("Fold correction"), "case_id"]
    )
    fold_trigger = learner["activity"].eq("Fold and package") & learner["case_id"].isin(
        correction_cases
    )
    learner["Rework Y/N"] = np.where(
        learner["activity"].eq("Fold correction") | fold_trigger, "Y", "N"
    )
    learner["Notes"] = np.select(
        [
            learner["activity"].eq("Fold correction"),
            fold_trigger,
            learner["activity"].eq("Wash") & learner["scenario"].eq("future_pull_5s"),
            learner["activity"].eq("Wash"),
        ],
        [
            "Packaging check failed; order returned for fold correction",
            "Packaging check triggered a return for fold correction",
            "Point-of-use detergent/softener; residual setup per compatible load",
            "Shared detergent/softener jug; setup repeated per compatible load",
        ],
        default="",
    )
    renamed = learner.rename(
        columns={
            "case_id": "Order ID",
            "load_id": "Load ID",
            "activity": "Activity Name",
            "occurrence": "Pass",
            "resource": "Role / Resource",
            "quantity_lb": "Order Weight (lb)",
            "load_count": "Compatible Loads",
            "queue_enter": "Queue Entry (elapsed min)",
            "setup_start": "Setup Start (elapsed min)",
            "work_start": "Work Start (elapsed min)",
            "work_end": "Work End (elapsed min)",
        }
    )
    columns = [
        "Order ID",
        "Load ID",
        "Activity Name",
        "Pass",
        "Role / Resource",
        "Order Weight (lb)",
        "Requires separate wash Y/N",
        "Compatible Loads",
        "Queue Entry (elapsed min)",
        "Setup Start (elapsed min)",
        "Work Start (elapsed min)",
        "Work End (elapsed min)",
        "P/T (min)",
        "W/T (min)",
        "S/T (min)",
        "Rework Y/N",
        "Notes",
    ]
    numeric = [
        "Order Weight (lb)",
        "Queue Entry (elapsed min)",
        "Setup Start (elapsed min)",
        "Work Start (elapsed min)",
        "Work End (elapsed min)",
        "P/T (min)",
        "W/T (min)",
        "S/T (min)",
    ]
    renamed[numeric] = renamed[numeric].round(1)
    # Learners verify these calculations from the published one-decimal
    # timestamps.  Recalculate after rounding so every displayed duration is
    # reproducible from the values visible in the same row.
    renamed["P/T (min)"] = (
        renamed["Work End (elapsed min)"] - renamed["Work Start (elapsed min)"]
    ).round(1)
    renamed["W/T (min)"] = (
        renamed["Setup Start (elapsed min)"] - renamed["Queue Entry (elapsed min)"]
    ).round(1)
    renamed["S/T (min)"] = (
        renamed["Work Start (elapsed min)"] - renamed["Setup Start (elapsed min)"]
    ).round(1)
    return renamed[columns].rename_axis(columns=None).reset_index(drop=True)


def activity_timing_summary(learner_log: pd.DataFrame) -> pd.DataFrame:
    """Create descriptive timing summaries from the learner event log."""
    rows: list[dict[str, object]] = []
    for activity, group in learner_log.groupby("Activity Name", sort=False):
        row: dict[str, object] = {
            "Activity Name": activity,
            "Activity Records": len(group),
        }
        for short_name in ("P/T", "W/T", "S/T"):
            values = group[f"{short_name} (min)"]
            row.update(
                {
                    f"{short_name} Sum": values.sum(),
                    f"{short_name} Minimum": values.min(),
                    f"{short_name} Median": values.median(),
                    f"{short_name} Mean": values.mean(),
                    f"{short_name} Maximum": values.max(),
                }
            )
        rows.append(row)
    return pd.DataFrame(rows).round(1)


def learner_order_summary(
    learner_log: pd.DataFrame, params: SimulationParameters = PARAMS
) -> pd.DataFrame:
    """Aggregate the displayed activity log into reproducible order measures.

    Wash and Dry records are load-level. Collapse their parallel records to an
    order-level activity span before adding durations across the order's path.
    VA time includes right-first-time work, including readiness notification.
    Staging supports delivery and is RNVA.
    """
    rows: list[dict[str, object]] = []
    for order_id, group in learner_log.groupby("Order ID", sort=True):
        arrival = float(
            group.loc[
                group["Activity Name"].eq("Drop-off and ticket"),
                "Queue Entry (elapsed min)",
            ].iloc[0]
        )
        ready = float(
            group.loc[
                group["Activity Name"].eq("Send readiness notification"),
                "Work End (elapsed min)",
            ].iloc[0]
        )
        eligible = arrival <= params.policy_cutoff_minute
        timing_rows: list[dict[str, object]] = []
        for activity_key, activity_group in group.groupby(
            ["Activity Name", "Pass"], sort=False
        ):
            # pandas types groupby keys as Hashable even when multiple grouping
            # columns guarantee a tuple at runtime.
            assert isinstance(activity_key, tuple)
            activity, activity_pass = activity_key
            if activity in {"Wash", "Dry"}:
                queue_entry = activity_group["Queue Entry (elapsed min)"].min()
                setup_start = activity_group["Setup Start (elapsed min)"].min()
                work_start = activity_group["Work Start (elapsed min)"].max()
                work_end = activity_group["Work End (elapsed min)"].max()
                processing = work_end - work_start
                waiting = setup_start - queue_entry
                setup = work_start - setup_start
            else:
                processing = activity_group["P/T (min)"].sum()
                waiting = activity_group["W/T (min)"].sum()
                setup = activity_group["S/T (min)"].sum()
            timing_rows.append(
                {
                    "Activity Name": activity,
                    "Pass": activity_pass,
                    "Right first time": not activity_group["Rework Y/N"].eq("Y").any(),
                    "P/T (min)": processing,
                    "W/T (min)": waiting,
                    "S/T (min)": setup,
                }
            )
        order_timing = pd.DataFrame(timing_rows)
        va = (
            order_timing["Activity Name"].isin(
                {"Wash", "Dry", "Fold and package", "Send readiness notification"}
            )
            & order_timing["Right first time"]
        )
        rows.append(
            {
                "Order ID": order_id,
                "Arrival (elapsed min)": arrival,
                "Ready and notified (elapsed min)": ready,
                "Operating L/T (min)": round(ready - arrival, 1),
                "Total P/T (min)": round(order_timing["P/T (min)"].sum(), 1),
                "Total W/T (min)": round(order_timing["W/T (min)"].sum(), 1),
                "Total S/T (min)": round(order_timing["S/T (min)"].sum(), 1),
                "VA time (min)": round(order_timing.loc[va, "P/T (min)"].sum(), 1),
                "Activity records": len(group),
                "Correction occurrences": int(
                    group["Activity Name"].eq("Fold correction").sum()
                ),
                "Compatible Loads": int(group["Compatible Loads"].iloc[0]),
                "Promise eligible Y/N": "Y" if eligible else "N",
                "Promise missed Y/N/NA": (
                    "Y" if ready > params.promised_ready_minute else "N"
                )
                if eligible
                else "NA",
            }
        )
    return pd.DataFrame(rows)


def export_experiment(
    events: pd.DataFrame,
    observations: pd.DataFrame,
    orders: pd.DataFrame,
    replications: pd.DataFrame,
    params: SimulationParameters = PARAMS,
    *,
    output_dir: Path,
) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    representative_run = select_representative_run(replications)
    representative_events = events.loc[
        events["scenario"].eq("current_batch")
        & events["simulation_run"].eq(representative_run)
    ]
    representative_observations = observations.loc[
        observations["scenario"].eq("current_batch")
        & observations["simulation_run"].eq(representative_run)
    ]
    representative_orders = orders.loc[
        orders["scenario"].eq("current_batch")
        & orders["simulation_run"].eq(representative_run)
    ]
    learner_log = learner_observation_log(representative_observations)

    outputs: dict[str, pd.DataFrame] = {
        "washnfold_representative_current_lifecycle_log.csv": representative_events,
        "washnfold_event_log.csv": learner_log,
        "washnfold_learner_order_summary.csv": learner_order_summary(
            learner_log, params
        ),
        "washnfold_representative_activity_summary.csv": activity_timing_summary(
            learner_log
        ),
        "washnfold_representative_order_metrics.csv": representative_orders,
        "washnfold_replication_metrics.csv": replications,
        "washnfold_replication_summary.csv": summarize_replications(replications),
        "washnfold_paired_scenario_comparison.csv": paired_comparison(replications),
        "washnfold_capacity_summary.csv": capacity_summary(observations, params),
        "washnfold_simulation_parameters.csv": pd.Series(asdict(params), name="value")
        .rename_axis("parameter")
        .reset_index(),
        "washnfold_representative_run.csv": pd.DataFrame(
            [
                {
                    "simulation_run": representative_run,
                    "selection_rule": "current-state multivariate medoid",
                }
            ]
        ),
    }
    existing = [output_dir / name for name in outputs if (output_dir / name).exists()]
    if existing:
        raise FileExistsError(f"Refusing to replace existing case evidence: {existing}")
    paths: dict[str, Path] = {}
    for filename, frame in outputs.items():
        path = output_dir / filename
        with path.open("x", newline="") as stream:
            frame.to_csv(stream, index=False)
        paths[filename] = path
    return paths


def export_full_intermediates(
    events: pd.DataFrame,
    observations: pd.DataFrame,
    orders: pd.DataFrame,
) -> Path:
    """Write bulky diagnostic tables outside the repository.

    These files are useful for ad hoc investigation but are not publication
    artifacts.  A unique system-temporary directory prevents them from
    polluting the worktree or appearing in a line-oriented code review.
    """
    output_dir = Path(tempfile.mkdtemp(prefix="mpi-washnfold-simulation-"))
    events.to_csv(output_dir / "washnfold_all_lifecycle_events.csv", index=False)
    observations.to_csv(
        output_dir / "washnfold_all_activity_observations.csv", index=False
    )
    orders.to_csv(output_dir / "washnfold_all_order_metrics.csv", index=False)
    return output_dir


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--replications", type=int, default=100)
    parser.add_argument(
        "--calendar-year",
        action="store_true",
        help="simulate 52 seasonally varied Fridays under every matched scenario",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="write publication-sized outputs here; omit to run without exporting",
    )
    parser.add_argument(
        "--full-export",
        action="store_true",
        help="write large diagnostic CSVs to a unique system-temporary directory",
    )
    args = parser.parse_args()

    if args.calendar_year:
        calendar = simulate_calendar_year()
        summary = calendar.groupby("scenario", sort=False).agg(
            violation_pct=(
                "policy_violation_rate",
                lambda values: values.mean() * 100,
            ),
            mean_lead=("mean_ready_operating_lead_time", "mean"),
            p90_lead=("p90_ready_operating_lead_time", "mean"),
            mean_setup=("mean_setup_minutes", "mean"),
        )
        print(summary.round(2).to_string())
        if args.output_dir is not None:
            args.output_dir.mkdir(parents=True, exist_ok=True)
            path = args.output_dir / "washnfold_calendar_year_metrics.csv"
            with path.open("x", newline="") as stream:
                calendar.to_csv(stream, index=False)
            print(f"Exported calendar-year metrics to {path}")
        return

    events, observations, orders, replications = simulate_experiment(args.replications)
    summary = replications.groupby("scenario", sort=False).agg(
        violation_pct=("policy_violation_rate", lambda values: values.mean() * 100),
        mean_lead=("mean_ready_operating_lead_time", "mean"),
        p90_lead=("p90_ready_operating_lead_time", "mean"),
        mean_wait=("mean_wait_minutes", "mean"),
        mean_setup=("mean_setup_minutes", "mean"),
        open_wip=("average_open_order_wip", "mean"),
        ready_by_close=("orders_ready_by_close", "mean"),
        backlog=("backlog_at_close", "mean"),
    )
    print(summary.round(2).to_string())
    print(
        f"\nRepresentative current-state run: {select_representative_run(replications)}"
    )
    if args.output_dir is not None:
        paths = export_experiment(
            events,
            observations,
            orders,
            replications,
            output_dir=args.output_dir,
        )
        print(f"Exported {len(paths)} files to {args.output_dir}")
    if args.full_export:
        temporary_output = export_full_intermediates(events, observations, orders)
        print(
            f"Exported full diagnostic tables to temporary directory: {temporary_output}"
        )


if __name__ == "__main__":
    main()
