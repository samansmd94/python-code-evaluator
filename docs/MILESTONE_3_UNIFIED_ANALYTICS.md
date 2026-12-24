# Unified evaluation history and dashboard

The read-only endpoints below combine official runs and custom evaluations. They
use a kind and numeric ID together, since the two tables have independent IDs.
Existing official endpoints remain available. No custom execution endpoint is
enabled by this work.

## History

`GET /api/evaluation-history` accepts `kind=all|official|custom`, a name
`search`, repeated `status` parameters, inclusive UTC dates `start_date` and
`end_date`, `sort=newest|oldest`, `limit` (1–100), and `offset`. The response
contains `items`, `total`, `limit`, and `offset`. Ordering uses creation
time, kind, and ID to resolve ties. Summaries omit source, case data and
execution ownership. Official records have no stored completion timestamp, so
their `completed_at` is null. The interface displays timestamps in local time.

Official reports open at `/history/{id}` and custom reports at
`/history/custom/{id}`. The latter uses the existing custom report API.

## Dashboard metrics

`GET /api/analytics/unified-dashboard?range=7d&kind=all` accepts 7- and
30-day UTC calendar windows. Overview, activity and recent records use the
selected kind and window. The breakdown always shows both kinds in the window.
Activity buckets use UTC creation dates, including days with no evaluations.

- Total evaluations include running and interrupted records.
- Completed evaluations have status `completed`, including runs with failed
  or errored cases.
- Runs with failed tests have at least one recorded failed case.
- Runs with errors have a recorded case error or a timeout, output limit,
  infrastructure error, internal error or interruption.
- Terminal failures include those run-level failures and invalid submissions.
  Categories can overlap.
- The test pass rate is passed cases divided by all recorded passed, failed
  and errored cases, multiplied by 100. Runs without known outcomes do not
  contribute to the denominator. The rate is null when that denominator is zero.

The application retains compatibility with revision 0005 for official reads;
custom records require revision 0006. Restart the backend after applying an
approved migration so it detects the available schema.
