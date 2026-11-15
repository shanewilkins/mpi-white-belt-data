"""Finite-day discrete-event model for the Chapter 1 DMV example."""

from __future__ import annotations

import argparse
import math
from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import NDArray

ArrivalPattern = Literal["poisson", "appointments"]
Closure = tuple[float, float]


@dataclass(frozen=True)
class Scenario:
    """Inputs for one simulated DMV operating day."""

    name: str
    customers: int
    operating_minutes: float
    mean_service_minutes: float
    service_cv: float
    arrival_pattern: ArrivalPattern
    appointment_arrival_cv: float = 0.5
    closure: Closure | None = None

    def validate(self) -> None:
        if self.customers <= 0:
            raise ValueError("customers must be positive")
        if self.operating_minutes <= 0:
            raise ValueError("operating_minutes must be positive")
        if self.mean_service_minutes <= 0:
            raise ValueError("mean_service_minutes must be positive")
        if self.service_cv < 0:
            raise ValueError("service_cv cannot be negative")
        if self.arrival_pattern not in {"poisson", "appointments"}:
            raise ValueError(f"unsupported arrival pattern: {self.arrival_pattern}")
        if self.appointment_arrival_cv <= 0:
            raise ValueError("appointment_arrival_cv must be positive")
        if self.closure is not None:
            start, end = self.closure
            if not 0 <= start < end <= self.operating_minutes:
                raise ValueError("closure must fall within operating minutes")


@dataclass(frozen=True)
class SimulationResult:
    """Customer-level result aggregated across repeated operating days."""

    scenario: str
    customers: int
    days: int
    visits: int
    visits_over_threshold: int
    threshold_minutes: float

    @property
    def percent_over_threshold(self) -> float:
        return 100 * self.visits_over_threshold / self.visits


BEFORE = Scenario(
    name="Before",
    customers=50,
    operating_minutes=480,
    mean_service_minutes=8.0,
    service_cv=0.5,
    arrival_pattern="poisson",
    closure=(240, 300),
)

AFTER = Scenario(
    name="After",
    customers=50,
    operating_minutes=480,
    mean_service_minutes=7.5,
    service_cv=0.5,
    arrival_pattern="appointments",
    appointment_arrival_cv=0.5,
)


def _lognormal_parameters(mean: float, cv: float) -> tuple[float, float]:
    sigma = math.sqrt(math.log1p(cv**2))
    mu = math.log(mean) - 0.5 * sigma**2
    return mu, sigma


def generate_arrivals(
    rng: np.random.Generator,
    scenario: Scenario,
) -> NDArray[np.float64]:
    """Generate one day's arrivals conditional on the scenario's daily count."""

    scenario.validate()

    if scenario.arrival_pattern == "poisson":
        # Conditional on the daily count, homogeneous Poisson arrival times are
        # ordered uniform draws over the operating day.
        return np.sort(
            rng.uniform(0, scenario.operating_minutes, size=scenario.customers)
        )

    shape = 1 / scenario.appointment_arrival_cv**2
    gaps = rng.gamma(shape=shape, scale=1.0, size=scenario.customers + 1)
    return scenario.operating_minutes * np.cumsum(gaps[:-1]) / gaps.sum()


def generate_service_times(
    rng: np.random.Generator,
    scenario: Scenario,
) -> NDArray[np.float64]:
    """Generate positive service times with the requested mean and CV."""

    scenario.validate()
    mu, sigma = _lognormal_parameters(
        scenario.mean_service_minutes,
        scenario.service_cv,
    )
    return rng.lognormal(mu, sigma, size=scenario.customers)


def simulate_visit_times(
    arrivals: NDArray[np.float64],
    service_times: NDArray[np.float64],
    *,
    closure: Closure | None = None,
) -> NDArray[np.float64]:
    """Return arrival-to-completion times for one first-come, first-served day.

    A closure represents a fixed interval when no new service may begin.
    Service already in progress at the start of the closure finishes normally.
    """

    if arrivals.shape != service_times.shape:
        raise ValueError("arrivals and service_times must have the same shape")
    if np.any(np.diff(arrivals) < 0):
        raise ValueError("arrivals must be sorted")
    if np.any(service_times <= 0):
        raise ValueError("service_times must be positive")

    visit_times = np.empty_like(arrivals, dtype=float)
    previous_completion = 0.0

    for index, (arrival, service_time) in enumerate(
        zip(arrivals, service_times, strict=True)
    ):
        service_start = max(float(arrival), previous_completion)
        if closure is not None and closure[0] <= service_start < closure[1]:
            service_start = closure[1]
        previous_completion = service_start + float(service_time)
        visit_times[index] = previous_completion - float(arrival)

    return visit_times


def simulate_scenario(
    scenario: Scenario,
    *,
    days: int,
    seed: int,
    threshold_minutes: float = 30,
) -> SimulationResult:
    """Simulate repeated independent days and aggregate the customer outcome."""

    scenario.validate()
    if days <= 0:
        raise ValueError("days must be positive")
    if threshold_minutes <= 0:
        raise ValueError("threshold_minutes must be positive")

    rng = np.random.default_rng(seed)
    visits_over_threshold = 0

    for _ in range(days):
        arrivals = generate_arrivals(rng, scenario)
        service_times = generate_service_times(rng, scenario)
        visit_times = simulate_visit_times(
            arrivals,
            service_times,
            closure=scenario.closure,
        )
        visits_over_threshold += int(np.count_nonzero(visit_times > threshold_minutes))

    visits = days * scenario.customers
    return SimulationResult(
        scenario=scenario.name,
        customers=scenario.customers,
        days=days,
        visits=visits,
        visits_over_threshold=visits_over_threshold,
        threshold_minutes=threshold_minutes,
    )


def main(*, days: int, seed: int) -> int:
    """Print the modeled before-and-after shares above the 30-minute threshold."""

    for offset, scenario in enumerate((BEFORE, AFTER)):
        result = simulate_scenario(scenario, days=days, seed=seed + offset)
        print(
            f"{scenario.name}: {result.percent_over_threshold:.1f}% of visits "
            f"exceed {result.threshold_minutes:.0f} minutes"
        )
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--days",
        type=int,
        default=10_000,
        help="Independent operating days to simulate (default: 10000).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=20260921,
        help="Base random seed (default: 20260921).",
    )
    arguments = parser.parse_args()
    raise SystemExit(main(days=arguments.days, seed=arguments.seed))
