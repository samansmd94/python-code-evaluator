# Phase 2B: Custom Evaluation Database Design

**Status: database foundation only; custom evaluation is not yet available.**

Phase 2B adds persistence structures for future custom evaluations. It does not
add an API, execute custom source, recover custom runs, import/export suites, or
change the frontend. Those responsibilities are deferred to later Phase 2
stages.

## Models and snapshots

- `CustomEvaluation` is independent of the official exercise catalog and stores
  a source snapshot, optional original filename metadata, selected function and
  normalized signature, comparison mode and tolerance, the complete ordered
  test-case JSON snapshot, planned case count, run status, result aggregates,
  timestamps, and internal execution lease fields.
- `CustomTestResult` belongs to exactly one custom evaluation and snapshots the
  case index/name, positional and keyword arguments, expected and actual JSON
  values, case status, safe error message, and duration.
- The parent-to-results relationship cascades on deletion at the database and
  ORM level. No deletion API is introduced.

The ordered test suite is stored once as a JSON array on `CustomEvaluation`.
Results are separate rows and do not replace or mutate this source snapshot.
The snapshot is independent of editor state and imported files. Fields intended
to remain unchanged after creation are name, filename metadata, source,
function name/signature, comparator settings, planned count, and test snapshot.
Only run lifecycle fields and result aggregates transition during execution.
Phase 2D must enforce that separation in application code and save terminal
aggregates and result rows atomically.

For `CustomTestResult`, a `passed` or `failed` status with JSON `null` in
`actual_output` means the function returned `None`; an error status with a null
actual means no usable return value was recorded. The status therefore
disambiguates a JSON null result from an unavailable result. The original case
snapshot also retains the required `expected` key, including an explicit null.

## Lifecycle and one active run

Run statuses use the existing vocabulary: `running`, `completed`,
`invalid_submission`, `timed_out`, `output_limit`, `infrastructure_error`,
`internal_error`, and `interrupted`. A completed run can include failed or
errored cases.

`planned_test_count` records the size of the stored suite. `total_tests` is the
number of recorded case outcomes, matching existing report semantics. Thus a
run-level timeout, infrastructure error, internal error, or interruption can
retain the planned suite while having zero outcomes and a null success rate.
Completed and invalid-submission outcomes require one recorded outcome per
planned case. For any recorded outcomes, `success_rate` is a percentage of
passed cases over all recorded cases (including case errors); without outcomes
it is null.

Running rows require an execution owner and lease expiry, null completion time,
zero outcomes, and null rate. Terminal rows require cleared ownership/lease and
a completion timestamp. The 120-second lease strategy follows the existing
official lifecycle; custom recovery is not implemented here. Phase 2D must
recover expired rows before acquiring a new custom-run slot.

A SQLite partial unique index on `status` where `status = 'running'` permits
many historical records but only one running custom evaluation across
independent sessions. This is a local database concurrency guard, not a task
queue or distributed execution system. It does not affect official evaluation
concurrency.

## Constraints and indexes

The migration constrains supported statuses, comparison mode/tolerance
consistency, UTF-8 source byte length (32 KiB), evaluation and case-name
lengths, test-suite snapshot byte size (256 KiB) and array/count (1–50),
nonnegative counts and durations, recorded count consistency, success-rate
nullability/range, lease state, complete outcome cardinality for
completed/invalid submissions, and zero recorded outcomes for run-level
failure states. Results require a parent, positive case index, supported case
status, nonnegative duration, JSON-array arguments and JSON-object keyword
arguments with a combined serialized size of at most 16 KiB, expected/actual
JSON values at most 8 KiB, and a unique case index per evaluation.

Indexes support deterministic history ordering, status/lease recovery scans,
and the one-active-run constraint. The result unique constraint also provides
the lookup/order index for a parent's case results.

SQLite constraints cannot fully validate each test snapshot object's required
keys and value types, positional-array/keyword-object structure, nested JSON
depth, per-case serialized byte limits, filename path-free form, selected
function identifier, finite numeric values in every nested JSON value, or the
mathematical formula for a supplied success rate. They also cannot enforce the
256 KiB limit on the complete imported document because only the case array is
stored; Phase 2C must separately bound the source import file and complete HTTP
request before JSON parsing. Those checks belong in the Phase 2C
request-validation layer and Phase 2D persistence service. Application code
must treat the snapshots as immutable after initial creation.

## Migration behavior

Alembic revision `0006_custom_evaluations` follows revision
`0005_durable_evaluation_lifecycle`. It creates only the two custom tables and
their indexes and constraints; it does not rebuild or alter official tables.
Downgrading to 0005 drops the custom tables and therefore removes custom
evaluation history. Official catalog and evaluation records remain intact.
