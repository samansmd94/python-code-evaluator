# Phase 2D.3: Custom Evaluation Lifecycle

**Status: lifecycle and persistence implemented; custom source execution and HTTP routes remain unavailable.**

This document describes the custom-specific persistence service. It uses
temporary SQLite databases in tests and accepts trusted, validated snapshots
plus mocked outcome records. The service does not invoke submitted source, a
Docker runner, or any other execution interface.

## Lifecycle and transactions

`CustomEvaluationService.create` receives a `PreparedCustomEvaluation`, checks
its shape again through the existing non-executing preparation path, and
commits the complete source, function, comparison, and ordered test snapshot
as a `running` record. It creates a private owner token and a 120-second lease.
The method returns an internal lease handle; public report schemas do not
contain the token or lease timestamp. The committed row is visible to an
independent session before any external work could begin.

Lifecycle methods require a service-scoped SQLAlchemy session with no active
transaction and no pending writes. They reject an unsuitable session rather
than committing or rolling back caller work. A report query may open a read
transaction, so later lifecycle mutations should use a fresh request/session.
No transaction is kept open while a future execution adapter works.

## Terminal results

`finalize` requires the matching lease owner and `running` status. It accepts
one outcome for every case index exactly once, derives case names, arguments,
and expected values from the stored snapshot, and applies the existing
`compare_results` comparator using the stored mode and tolerance. Returned JSON
`null` is recorded as a returned value; error outcomes keep a null actual value
and a status-specific safe message. Completed outcomes, their aggregate
counts/rate, and the terminal state are committed in one transaction.

Success rate is `passed / recorded outcomes * 100`; individual case errors
remain in that denominator. A whole-run timeout, output-limit failure,
infrastructure error, or internal error creates no result rows and retains a
null success rate. Those transitions use fixed safe messages and require the
same owner and running state. A syntax or missing-function case outcome marks
the run `invalid_submission` while preserving the recorded case outcomes.

The service validates returned values as bounded JSON-compatible values. The
database model also enforces its JSON shape and byte constraints. Snapshot
fields are protected from modification by this service's API, not by database
triggers; code with direct ORM access could still change them. Future callers
must continue to treat those fields as immutable.

## Recovery and concurrency

The existing partial unique index allows only one row with `running` status.
Before a new run competes for the slot, `create` runs the short idempotent
recovery update for expired custom leases, then commits the new running row in
a separate transaction. An unexpired active row still occupies the slot. The
specific SQLite unique-index violation maps to `ActiveCustomEvaluationError`;
unrelated integrity errors are re-raised. A terminal run releases that slot.

`recover` atomically changes expired running custom rows to `interrupted`,
clears ownership and lease, records a safe interruption message and completion
time, and preserves the snapshot. It creates no outcomes and never reruns
source. Repeated recovery is idempotent. Finalization and run-failure updates
require a conditional match on both running status and owner, so late results
cannot overwrite a recovered evaluation. Lease expiry is evidence that a run
is overdue, not proof that an external process has stopped.

## Service-layer reports

`get_report` returns the complete input snapshot, lifecycle fields, safe
failure information, and ordered results using service-layer Pydantic schemas.
The schemas omit owner and lease metadata. No custom report or submission HTTP
endpoint is registered in this phase; unified history and analytics remain
deferred.

## Outstanding execution integration

The service has no runner dependency. Phase 2D.4 must coordinate it with the
existing isolated Docker boundary after the separate execution protocol work
supports custom `args` and `kwargs`. Expected outputs and comparison settings
must remain in the backend. A Docker failure should use the safe run-level
failure path; no in-process fallback is allowed. Actual execution, container
cleanup verification for custom requests, and end-to-end Docker behavior are
not established by the mocked lifecycle tests.
