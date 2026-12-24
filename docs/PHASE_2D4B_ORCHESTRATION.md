# Phase 2D.4B: Custom Submission Orchestration Foundation

## Scope and implementation

`CustomEvaluationOrchestrator` coordinates request validation, snapshot
preparation, durable running-record creation, an injected outcome adapter,
terminal persistence, and report creation. It reuses
`prepare_custom_evaluation` and `CustomEvaluationService`; it does not duplicate
source validation, comparison, aggregation, lease management, or persistence.

The service is not registered in FastAPI and has no default adapter. Tests
inject trusted fake adapters. This foundation does not execute submitted
source and does not provide a production custom submission endpoint.

## Data sent to the adapter

The adapter receives only source code, the selected function name, and ordered
case indexes with positional and keyword arguments. Expected values and
comparison settings are deliberately omitted. The lifecycle service compares
the adapter's returned values against expected values in the saved backend
snapshot.

Whole-run failures use a separate result type for timeout, output-limit,
infrastructure, and internal errors. Such failures create terminal reports
with no invented case outcomes and a null success rate.

## Session ownership and transaction boundaries

The orchestrator owns its session factory and opens a fresh short-lived session
for each lifecycle operation:

1. Validate and prepare before opening a database session.
2. Create and commit the `running` record; close that session.
3. Call the injected adapter with no database session or transaction open.
4. Open another fresh session to persist either terminal results or a safe
   run-level failure.

The lifecycle service's unique active-run constraint remains the authority for
concurrency. Its expired-lease recovery runs during creation. Active-run
conflicts propagate as `ActiveCustomEvaluationError` for a later HTTP 409
mapping. An expired record is recovered according to the existing lease policy
before the new slot is acquired.

Application startup now also runs custom expired-lease recovery when the
custom schema is present. At the known `0005_durable_evaluation_lifecycle`
revision, where both custom tables are absent, startup skips only custom
recovery and preserves official recovery. A partial custom schema, a missing
custom schema at another revision, or a database inspection/recovery failure
is surfaced; startup does not create tables or run migrations. Report retrieval
itself remains read-only.

## Failure behavior

Validation failures happen before record creation. Malformed or incomplete
adapter batches are rejected by lifecycle validation; the attempted result
transaction rolls back, then the still-owned run is marked `internal_error`
without test rows. Unexpected adapter exceptions receive the same safe
terminal status and are surfaced as `CustomEvaluationOrchestrationError`,
which contains the saved evaluation ID but not the original exception text.
If the run has already been recovered or otherwise finalized, a late result
cannot overwrite it. If the database cannot persist a terminal state, the
record may remain running until lease recovery; lease expiry is not proof that
the original process stopped.

Unexpected post-creation failures store elapsed milliseconds measured with a
monotonic clock. The measurement begins after the running record is committed,
immediately before adapter request preparation, and ends when the failure is
handled. Wall-clock timestamps remain lifecycle metadata. Successful and typed
whole-run outcomes continue to use the duration supplied by the adapter. If
failure persistence itself is unavailable, the safe orchestration exception
retains the evaluation ID and lease recovery remains necessary.

The 120-second lease does not terminate external work. Recovery can mark a run
interrupted and allow a later database slot acquisition while an old external
process might still be alive. Thus the active-row constraint is not proof of
exclusive external execution; process termination and late-result behavior
must be verified separately when a real adapter is introduced.

## Future HTTP contract (not implemented here)

The planned route remains `POST /api/custom-evaluations` and is not registered
in this phase. Recommended semantics are:

- `201` with the final report for a processed evaluation, including completed
  runs whose individual cases failed.
- `409` for an active evaluation conflict, and `409` when a late outcome finds
  the evaluation already interrupted. These must have distinct machine-readable
  codes; an interrupted response should include that saved evaluation ID.
- `413` for request or source size limits, and `422` for invalid input or an
  unsupported selected function.
- `500` for unexpected internal failures, with the durable evaluation ID when
  one exists.
- `503` for isolated execution unavailability, with the durable evaluation ID.

The official API already uses an error `detail` object with `message` and
`evaluation_id` for `503` (`ExecutionFailureDetail`). That shape can be reused.
It has no stable `code` field, however, so reliably distinguishing two `409`
conditions requires a small custom error schema or an additive `code` field in
the future endpoint contract. `ActiveCustomEvaluationError` also does not
currently carry the active evaluation ID; the future handler would need a safe
lookup if it chooses to include that ID. No submission endpoint or response
mapping is implemented here.

Interrupted evaluations use the existing `interrupted` lifecycle status and
are never rerun during recovery.

## Remaining execution work

A future adapter must be separately reviewed and connected to the existing
restricted Docker execution boundary. It must not execute source in FastAPI,
must not receive expected outputs, and must preserve the existing network,
resource, output, timeout, protocol, and cleanup controls. Docker isolation
reduces risk but is not an absolute security boundary. These tests establish
application orchestration with mocks only; they do not establish custom
execution compatibility inside Docker.
