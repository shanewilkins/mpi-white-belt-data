"""
Use Kingman's approximation to illustrate how queueing delay changes as daily
customer volume approaches service capacity.

The script compares random Poisson arrivals with more evenly spaced,
appointment-based arrivals. It assumes a single server and holds service time
and service-time variability constant so that arrival volume and arrival
variability are the only differences between the two curves.

https://en.wikipedia.org/wiki/Kingman%27s_formula
"""

import argparse
import math

import polars as pl


def kingman(
    arrival_rate: float,
    mean_service_time: float,
    arrival_cv: float,
    service_cv: float,
) -> float:
    """Return expected queueing time in minutes for a stable single-server queue."""

    if arrival_rate < 0:
        raise ValueError("arrival_rate cannot be negative")
    if mean_service_time <= 0:
        raise ValueError("mean_service_time must be positive")
    if arrival_cv < 0 or service_cv < 0:
        raise ValueError("coefficients of variation cannot be negative")

    utilization = arrival_rate * mean_service_time
    if utilization >= 1:
        return math.inf

    utilization_factor = utilization / (1 - utilization)
    variability_factor = (arrival_cv**2 + service_cv**2) / 2

    return utilization_factor * variability_factor * mean_service_time


def main(
    min_customers: int,
    max_customers: int,
    mean_service_time: float,
    service_cv: float,
    appointment_arrival_cv: float,
) -> int:
    """Print expected waits by daily volume for two arrival patterns."""

    if min_customers < 0:
        raise ValueError("min_customers cannot be negative")
    if max_customers < min_customers:
        raise ValueError("max_customers must be at least min_customers")
    if not 0 <= appointment_arrival_cv < 1:
        raise ValueError("appointment_arrival_cv must be at least 0 and less than 1")

    operating_time = 8 * 60
    arrival_patterns = (
        ("Poisson", 1.0),
        ("Appointments", appointment_arrival_cv),
    )
    data: list[tuple[int, str, str]] = []

    for customer_count in range(min_customers, max_customers + 1):
        arrival_rate = customer_count / operating_time

        for pattern_name, arrival_cv in arrival_patterns:
            wait = kingman(
                arrival_rate=arrival_rate,
                mean_service_time=mean_service_time,
                arrival_cv=arrival_cv,
                service_cv=service_cv,
            )
            expected_wait = "Over capacity" if math.isinf(wait) else f"{wait:.1f}"
            data.append((customer_count, pattern_name, expected_wait))

    df = pl.DataFrame(
        data,
        schema=["Customers", "Arrival pattern", "Expected wait (minutes)"],
        orient="row",
    )
    print(df)

    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=(
            "Compare expected waits for Poisson and appointment-based arrivals."
        )
    )
    parser.add_argument(
        "--min-customers",
        type=int,
        required=True,
        help="The smallest daily customer volume to evaluate.",
    )
    parser.add_argument(
        "--max-customers",
        type=int,
        required=True,
        help="The largest daily customer volume to evaluate.",
    )
    parser.add_argument(
        "--mean-service-time",
        type=float,
        required=True,
        help="The mean service time in minutes per customer.",
    )
    parser.add_argument(
        "--service-cv",
        type=float,
        required=True,
        help="The coefficient of variation of service times.",
    )
    parser.add_argument(
        "--appointment-arrival-cv",
        type=float,
        default=0.5,
        help=(
            "The illustrative coefficient of variation for appointment arrivals "
            "(default: 0.5)."
        ),
    )
    args = parser.parse_args()

    main(
        min_customers=args.min_customers,
        max_customers=args.max_customers,
        mean_service_time=args.mean_service_time,
        service_cv=args.service_cv,
        appointment_arrival_cv=args.appointment_arrival_cv,
    )
