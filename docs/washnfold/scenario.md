# Wash n' Fold White Belt Case Implementation Brief

Status: approved implementation contract
Decision date: 2026-09-04

## Purpose

Use a transparent, plausibly calibrated simulation to supply the White Belt
Wash n' Fold case with concrete current-state observations in Chapter 8 and
matched future-state results in Chapter 12. The case should demonstrate that
flow and pull can sharply reduce queueing and make delivery performance more
robust to ordinary uncertainty without adding production capacity.

## Fixed Case Decisions

- The unit of flow is one customer order. Customer orders are never mixed.
- The mapped process starts at order drop-off and stops when the completed
  order is staged and the customer is notified that it is ready. Customer
  travel, pickup, and payment are outside this improvement boundary.
- The Wash n' Fold operation is a dedicated cell inside a larger self-service
  laundromat. The cell has two workers, six dedicated washer positions, six
  dedicated dryer positions, and two folding stations.
- Washers are nominal 30-pound commercial machines operated to a 24-pound
  planned load limit.
- Order weight and sorting requirements vary. Lights/whites, darks/brights,
  fabric-care needs, and soil level may require an order to be split into
  compatible loads. Loads from one order must reunite before folding.
- The case is fictional and the observations are simulated, but assumptions
  should remain operationally plausible and be stated plainly.

## Performance and Experimental Contract

- Chapter 6 and Chapter 8 use one SMART goal: reduce the percentage of
  same-day orders dropped off by 9:00 a.m. but not ready and notified by
  5:00 p.m. from approximately 28% to 10% within 30 days.
- Matched simulation runs use identical arrivals, order attributes, service
  times, and rework conditions across policies.
- The principal contrast is a current batch/push release system versus a
  future flow/pull system with visible FIFO positions and an order-level WIP
  limit. The future state also notifies customers immediately when an order is
  ready.
- The calibrated Friday demand stream averages approximately 38 orders arriving
  between 7:00 a.m. and 11:00 a.m. Its average rate over the full operating day
  remains below the cell's estimated physical bottleneck capacity.
- The current crew releases FIFO groups of three orders and does not release the
  next wash batch until every order in the active batch has cleared drying.
  This serial batch rule leaves nominal capacity idle and creates the central
  flow penalty; it does not remove or add resources.
- No employees, machines, folding stations, operating time, or nominal machine
  speed are added in the future state.
- Keep an internal pull-only scenario so the effect of release control can be
  distinguished from the smaller 5S setup-time effect and from eliminating
  notification batching.
- Acceptance criteria are materially lower mean and P90 ready lead time,
  queue/control delay, WIP, and promise-violation rate; improvement in most
  matched replications; and no worse by-close completions or backlog.
- Treat 10% as the SMART-goal threshold, not a simulation calibration target.
  Report the matched future-state result even when the model reasonably
  outperforms the goal.
- Use Little's Law only with consistent boundaries: full-run average open-order
  WIP with arrival-to-ready lead time, or full-run released WIP with
  release-to-production-complete lead time. Keep the by-close WIP snapshot
  separate because it is a censored operational measure.

## Changeover and 5S Treatment

- The current state intentionally contains an obvious workplace-design flaw:
  washing powder and fabric softener are stored in one shared large jug that
  must be found, fetched, measured, and passed among washer positions.
- Record this as approximately 1–2 minutes of loose washer setup
  time per load. Do not construct an elaborate contention model for the jug.
- The future state places labeled supplies at the point of use and leaves a
  small residual setup time. This is a modest, separately identifiable 5S
  contribution rather than the main source of system improvement.
- Chapter 11 should explain 5S primarily as an enabler of stable flow and pull:
  point-of-use supplies, FIFO/WIP locations, visual pull signals, standard
  release rules, status visibility, and sustainment audits. Do not imply that
  cleaning alone solved the queueing problem.

## Data and Curriculum Contract

- Select one representative current-state Friday objectively as the run nearest
  the multivariate current-state median, without inspecting its future-state
  effect. Use 52 matched calendar Fridays for the Chapter 12 solution.
- Publish a canonical long lifecycle event log plus a readable learner table.
  Keep the stable Order ID on every row; add a Load ID and one row per physical
  load for Wash and Dry. Order-level activities retain one row per order-step.
  Preserve relevant context, queue entry, work start, work end, P/T, W/T, S/T, and
  rework evidence.
- The event log is foundational. The process map worksheet is an aggregated
  projection of comparable activity records; the map displays selected summaries
  with an explicit average label or legend, sample basis, and evidence reference.
  Keep the existing observation-sheet filenames for download compatibility,
  but title the instrument Process Map Worksheet.
- The learner log also preserves occurrence and role/resource fields and setup
  start. Publish a learner order summary derived from its displayed timestamps.
- Display times to one decimal place and derive learner-facing calculations
  from the displayed values.
- Chapter 7 introduces the observation/event log and per-record P/T/W/T/S/T.
  Chapter 8 teaches count/sum/mean aggregation for the Map Summary Sheet, keeps
  load summaries distinct from order summaries, and transfers selected means
  to the map while warning that the mean hides variation.
- Chapter 9 formally teaches distributions, the conventional five-number
  summary, P90, customer-promise violations, and process-level metrics through
  interpretation of tables and notebook-generated figures. Little's Law remains
  an averages-only relationship, and White Belt learners are not required to
  create statistical plots.
- Chapter 9 teaches count, sum, minimum, maximum, range, mean, median, and mode
  by hand. Use load counts for mode. Standard deviation, coefficient of
  variation, and software-driven analysis remain deferred beyond this arc.
- Use nearest-rank P90 for pencil-and-paper exercises and label the convention.
  Technical simulation exports retain their interpolated P90. Do not silently
  mix those methods or full-precision results with displayed-timestamp answers.
- Differentiate all 39 representative orders from the 21 promise-eligible orders;
  calculate the promise rate only over the eligible cohort. Cohort sums/counts,
  frequency-weighted correction, and time-weighted WIP must keep their denominators.
- Chapter 10 diagnoses evidence-supported wastes and uses P90 and promise
  performance. `Not evidenced` remains a valid waste classification.
- Chapter 12 compares the current and future states using matched calendar-year
  results and separates the dominant flow/pull effect from smaller supporting
  changes.
- Chapter 12 asks for a countermeasure proposal before revealing the tested
  package. Learners reconstruct only one after-state order (WNF-001, Friday 91)
  and use a supplied 21-eligible-order table for a small amount of arithmetic.
  The matched 52-calendar-Friday scenario comparison belongs in the worked
  answer to Exercise 8, after a provisional Check/Act judgment. Each scenario
  receives the same underlying arrivals and work requirements for each Friday;
  an illustrative annual arrival cycle ranges from 15% below to 15% above the
  typical intensity. This seasonal pattern is a simulation assumption, not a
  claim about an actual laundromat. The answer distinguishes mean
  daily interpolated P90 from nearest-rank or pooled P90, and mean daily
  violation rates from pooled eligible-order rates. It does not claim a real
  pilot or a separately tested 5S-only effect.
- Reproduce the after-state excerpt with `run_simulation(SCENARIOS[-1],
  BASE_SEED + 91, run_id=91)`, followed by `activity_observations`,
  `learner_observation_log`, and `learner_order_summary`. Broader answer figures
  derive from `washnfold_calendar_year_metrics.csv`.
- Participant verification in Chapter 8 must expose at least one discrepancy:
  a first-pass visual draft collapses the load records into one machine load per
  order even though the log and operator show that loads split and reunite
  before folding. Learners record accepted and rejected revisions with reasons.
- Reflection prompts should ask why uncertain arrivals, order weights, sorting
  needs, and load counts harm a batch/push system more than a controlled
  flow/pull system. The lesson is robustness to uncertainty, not its removal.

## Value-classification clarification — 2026-10-21

Historical implementation note: the combined-record timing limitation below was
superseded by the separate simulated activities specified on 2026-10-22.
The right-first-time and fairness principles remain in force.

- Apply VA, RNVA, and NVA to distinct activities from a stated customer result.
- Require right-first-time work for VA; failed initial Fold and package attempts and correction are NVA.
- Staging is RNVA; readiness notification is VA because it delivers actionable customer information. The combined event-log record has no measured split. Identify both activities and their classifications in the combined map box without inventing separate times.
- The existing `VA time (min)` learner-export field now contains separately identifiable correct-first-pass VA time. It excludes the unknown VA portion of Stage and notify and is therefore a lower bound.
- Friday 91 identified VA sums are 3,496.8 minutes before and 3,497.1 after. The corresponding lower bounds on PCE are 13.5% and 28.5%; lead times, timestamps, correction counts, and promise outcomes do not change.
- Keep the distinction between customer value and the fairness or legitimacy of the service purpose explicit.

## Separate staging and notification — 2026-10-22

- Replace the combined activity with `Stage for collection` (RNVA) and
  `Send readiness notification` (VA) in every scenario, map, log, and readout.
- Retain the existing combined service draw, with a mean of four minutes, and
  allocate 75% to staging and 25% to notification. This is an explicit simulation
  assumption, not evidence recovered from the previous combined log. It adds no
  random draws and preserves the existing arrivals, order attributes, setup,
  correction conditions, and total service requirements.
- Keep the notification gate before both activities. The employee remains
  assigned continuously across staging and notification; there is no new
  handoff, resource request, or intervening queue. The notification-batch queue
  therefore delays staging as well as notification in the current state.
- Readiness is the end of `Send readiness notification`. Include that activity
  in VA time; continue excluding failed packaging attempts and correction.
  The existing `VA time (min)` column now contains all VA time under the stated
  order-level elapsed-time allocation, rather than a lower bound caused by
  missing notification timestamps.
- Representative Friday 91 remains selected by the existing medoid rule.
  Its log has 330 activity records, including 39 staging and 39 notification
  records; WNF-003 has ten records. Customer milestones and promise outcomes
  are preserved.
- VA sums from displayed timestamps are 3,535.3 minutes before and 3,535.7 after;
  operating lead-time sums remain 25,840.5 and 12,256.6. PCE is 13.7% and 28.8%.
  The small before/after VA difference reflects timestamp rounding.
- Preserve the mapping lesson in a short Pro Tip explaining why the original
  combined box was refined. Do not require learners to reconstruct missing
  substep timings or maintain the superseded lower-bound caveat.

## Delivery Sequence

1. Correct, refactor, validate, and tune the simulation.
2. Freeze and export the representative current-state Friday.
3. Rebuild Chapter 8, its SPPM, exercises, sidecar, and downloadable data from
   that evidence.
4. Reconcile Chapter 6 language with the finalized baseline and boundary.
5. Align Chapters 9–13 and publication/offline-data rules.
6. Run curriculum, solution-freshness, data-integrity, HTML/PDF, and visual
   checks.
