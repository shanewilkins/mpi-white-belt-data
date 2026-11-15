# Data Dictionary

The migration preserves all original fields and values.
See scenario.md and provenance.md for scope and limitations.

## washnfold_representative_current_lifecycle_log.csv
1632 records; fields: `case_id`, `load_id`, `activity`, `lifecycle`, `timestamp_minute`, `quantity_lb`, `requires_separate_wash`, `load_count`, `resource`, `queue_length`, `scenario`, `simulation_run`, `occurrence`.

## washnfold_event_log.csv
330 records; fields: `Order ID`, `Load ID`, `Activity Name`, `Pass`, `Role / Resource`, `Order Weight (lb)`, `Requires separate wash Y/N`, `Compatible Loads`, `Queue Entry (elapsed min)`, `Setup Start (elapsed min)`, `Work Start (elapsed min)`, `Work End (elapsed min)`, `P/T (min)`, `W/T (min)`, `S/T (min)`, `Rework Y/N`, `Notes`.

## washnfold_learner_order_summary.csv
39 records; fields: `Order ID`, `Arrival (elapsed min)`, `Ready and notified (elapsed min)`, `Operating L/T (min)`, `Total P/T (min)`, `Total W/T (min)`, `Total S/T (min)`, `VA time (min)`, `Activity records`, `Correction occurrences`, `Compatible Loads`, `Promise eligible Y/N`, `Promise missed Y/N/NA`.

## washnfold_representative_activity_summary.csv
8 records; fields: `Activity Name`, `Activity Records`, `P/T Sum`, `P/T Minimum`, `P/T Median`, `P/T Mean`, `P/T Maximum`, `W/T Sum`, `W/T Minimum`, `W/T Median`, `W/T Mean`, `W/T Maximum`, `S/T Sum`, `S/T Minimum`, `S/T Median`, `S/T Mean`, `S/T Maximum`.

## washnfold_representative_order_metrics.csv
39 records; fields: `scenario`, `simulation_run`, `case_id`, `arrival`, `production_complete`, `production_release`, `ready_and_notified`, `processing_minutes`, `wait_minutes`, `setup_minutes`, `rework_occurrences`, `quantity_lb`, `requires_separate_wash`, `load_count`, `control_wait`, `ready_operating_lead_time`, `production_operating_lead_time`, `policy_eligible`, `policy_violation`, `ready_by_close`.

## washnfold_replication_metrics.csv
400 records; fields: `scenario`, `simulation_run`, `seed`, `events_recorded`, `simulation_minutes`, `orders_arrived`, `orders_policy_eligible`, `orders_ready_by_close`, `backlog_at_close`, `throughput_by_close_per_hour`, `policy_violations`, `policy_violation_rate`, `mean_ready_operating_lead_time`, `mean_production_operating_lead_time`, `median_ready_operating_lead_time`, `p90_ready_operating_lead_time`, `mean_wait_minutes`, `mean_control_wait`, `mean_processing_minutes`, `mean_setup_minutes`, `average_open_order_wip`, `average_released_wip`, `full_run_horizon_minutes`, `full_run_throughput_per_hour`, `full_run_average_open_order_wip`, `little_law_open_throughput_per_hour`, `full_run_average_released_wip`, `little_law_released_throughput_per_hour`.

## washnfold_replication_summary.csv
100 records; fields: `scenario`, `metric`, `mean`, `ci95_low`, `ci95_high`.

## washnfold_paired_scenario_comparison.csv
33 records; fields: `comparison`, `metric`, `current_mean`, `scenario_mean`, `mean_difference`, `mean_percent_change`, `replications_lower_pct`, `replications_higher_pct`.

## washnfold_capacity_summary.csv
4 records; fields: `scenario`, `mean_orders_per_day`, `mean_demand_orders_per_operating_hour`, `employee_capacity_orders_per_hour`, `washer_capacity_orders_per_hour`, `dryer_capacity_orders_per_hour`, `folding_capacity_orders_per_hour`, `bottleneck_capacity_orders_per_hour`.

## washnfold_simulation_parameters.csv
26 records; fields: `parameter`, `value`.

## washnfold_representative_run.csv
1 records; fields: `simulation_run`, `selection_rule`.

## washnfold_calendar_year_metrics.csv
208 records; fields: `scenario`, `simulation_run`, `seed`, `events_recorded`, `simulation_minutes`, `calendar_week`, `seasonal_demand_factor`, `orders_arrived`, `orders_policy_eligible`, `orders_ready_by_close`, `backlog_at_close`, `throughput_by_close_per_hour`, `policy_violations`, `policy_violation_rate`, `mean_ready_operating_lead_time`, `mean_production_operating_lead_time`, `median_ready_operating_lead_time`, `p90_ready_operating_lead_time`, `mean_wait_minutes`, `mean_control_wait`, `mean_processing_minutes`, `mean_setup_minutes`, `average_open_order_wip`, `average_released_wip`, `full_run_horizon_minutes`, `full_run_throughput_per_hour`, `full_run_average_open_order_wip`, `little_law_open_throughput_per_hour`, `full_run_average_released_wip`, `little_law_released_throughput_per_hour`.
