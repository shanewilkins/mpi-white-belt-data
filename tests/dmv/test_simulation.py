from dataclasses import replace

import numpy as np
import pytest

from mpi_white_belt_data.cases.dmv.model.dmv_des import (
    AFTER,
    BEFORE,
    generate_arrivals,
    simulate_scenario,
    simulate_visit_times,
)


def test_poisson_arrivals_are_sorted_and_inside_operating_day() -> None:
    arrivals = generate_arrivals(np.random.default_rng(42), BEFORE)

    assert len(arrivals) == BEFORE.customers
    assert np.all(np.diff(arrivals) >= 0)
    assert np.all(arrivals >= 0)
    assert np.all(arrivals < BEFORE.operating_minutes)


def test_appointment_arrivals_are_sorted_and_inside_operating_day() -> None:
    arrivals = generate_arrivals(np.random.default_rng(42), AFTER)

    assert len(arrivals) == AFTER.customers
    assert np.all(np.diff(arrivals) >= 0)
    assert np.all(arrivals >= 0)
    assert np.all(arrivals < AFTER.operating_minutes)


def test_fixed_closure_delays_service_that_would_begin_during_closure() -> None:
    arrivals = np.array([230.0, 245.0])
    service_times = np.array([5.0, 5.0])

    visit_times = simulate_visit_times(
        arrivals,
        service_times,
        closure=(240.0, 300.0),
    )

    assert visit_times.tolist() == [5.0, 60.0]


def test_service_in_progress_at_closure_start_finishes_normally() -> None:
    arrivals = np.array([235.0, 242.0])
    service_times = np.array([10.0, 5.0])

    visit_times = simulate_visit_times(
        arrivals,
        service_times,
        closure=(240.0, 300.0),
    )

    assert visit_times.tolist() == [10.0, 63.0]


def test_simulation_is_reproducible_for_a_fixed_seed() -> None:
    first = simulate_scenario(AFTER, days=25, seed=17)
    second = simulate_scenario(AFTER, days=25, seed=17)

    assert first == second


def test_default_scenarios_reproduce_the_chapter_comparison() -> None:
    before = simulate_scenario(BEFORE, days=2_000, seed=20260921)
    after = simulate_scenario(AFTER, days=2_000, seed=20260922)

    assert 50 < before.percent_over_threshold < 57
    assert 2 < after.percent_over_threshold < 7


@pytest.mark.parametrize(
    ("scenario", "message"),
    [
        (replace(BEFORE, customers=0), "customers must be positive"),
        (replace(AFTER, appointment_arrival_cv=0), "must be positive"),
        (replace(BEFORE, closure=(300, 240)), "closure must fall"),
    ],
)
def test_invalid_scenarios_are_rejected(scenario, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        scenario.validate()
