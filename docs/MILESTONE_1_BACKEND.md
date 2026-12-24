# Milestone 1: Custom Evaluator Backend Readiness

**Status:** Validation, persistence, lifecycle, report retrieval, and mocked
application orchestration are implemented. Custom source execution through an
HTTP submission endpoint is not available.

## Available custom API

All routes are under `/api`:

| Route | Request | Success response | Errors |
| --- | --- | --- | --- |
| `POST /custom-evaluations/inspect` | JSON `SourceInspectionRequest`: `source_code` and optional `original_filename` | `SourceInspectionRead` with `syntax_valid`, detected top-level functions, unsupported targets, and an optional diagnostic | `413` source/body limit; `422` invalid request/source |
| `POST /custom-evaluations/test-suites/validate` | Raw JSON document; legacy positional suites also require `suite_name` and `function_name` query parameters | Canonical `CustomTestSuiteDocument` | `413` suite/body limit; `422` invalid suite or request |
| `GET /custom-evaluations/{custom_evaluation_id}` | Positive integer path identifier | `CustomEvaluationRead` report | `404` unknown report; `422` malformed or non-positive identifier |

Custom route errors use the usual FastAPI outer envelope and a stable detail
object:

```json
{
  "detail": {
    "code": "invalid_test_suite",
    "message": "The test suite document is invalid."
  }
}
```

Validation endpoint codes include `request_too_large`, `source_too_large`,
`test_suite_too_large`, `invalid_request`, `invalid_source`,
`invalid_test_suite`, and `custom_evaluation_not_found`. A durable report
failure may include `evaluation_id`. The official API's existing error
responses are unchanged.

Inspection is static parsing only: syntax errors are represented in a 200
inspection result with `syntax_valid: false`; a complexity limit is represented
by `syntax_valid: null` and an `inspection_limit` diagnostic. Neither outcome
executes source. Suite validation parses and canonicalizes JSON, rejects
duplicate keys, and does not persist or execute it. The report route is
read-only and returns saved snapshots/results while omitting internal owner
and lease fields.

The configured complete custom request budget is 512 KiB. Source is limited to
32 KiB of UTF-8 bytes. Raw imported suite documents are limited to 256 KiB;
the canonical test-suite snapshot has a separate 256 KiB limit. These limits
are enforced at the corresponding request, validation, and database layers.

## Future submission contract (not exposed)

`POST /api/custom-evaluations` is intentionally **not registered**. The
orchestration service is not attached to an HTTP route and has no production
execution adapter. Its current tests use trusted fake adapters only. Do not
present the Custom Evaluator interface as capable of running user code until
the execution adapter has been implemented and independently reviewed.

When execution is authorized and verified, the proposed status contract is:

| HTTP status | Meaning | Stable error code where applicable |
| --- | --- | --- |
| `201` | Processing reached a terminal report; completed runs may include failed/error cases | — |
| `409` | Another custom evaluation is active | `active_evaluation_conflict` |
| `409` | The durable evaluation was interrupted before a report was completed | `evaluation_interrupted` |
| `413` | Request, source, or suite exceeds its applicable limit | `request_too_large`, `source_too_large`, or `test_suite_too_large` |
| `422` | Request is invalid or selected function is unsupported | `invalid_request` or `unsupported_function` |
| `500` | Unexpected internal failure after safe handling | `internal_error` |
| `503` | Isolated execution infrastructure is unavailable | `execution_unavailable` |

The response body would use `CustomEvaluationRead` for `201`. Error bodies
would use `CustomAPIErrorResponse`; include the durable evaluation ID when a
record was created. Active conflict and interruption must remain distinct by
code. The current active-conflict exception does not contain the active record
ID, so that ID should not be promised unless safely resolved in a future API
change. No raw internal exception, ownership token, lease value, Docker detail,
or filesystem path should be returned.

## Execution and compatibility boundary

The custom lifecycle and orchestration reuse the custom snapshot, comparator,
atomic result persistence, leases, recovery, and report service. The
orchestrator passes source, function name, and case `args`/`kwargs` to an
injected adapter, but expected values and comparison settings remain in the
backend snapshot. No adapter currently runs that request.

The existing official v2 Docker worker accepts positional `input_data` and
calls the selected function with positional arguments. It does not implement
the custom keyword-argument contract, and it must not be changed implicitly by
this milestone. A separately versioned and reviewed image/protocol integration
is required before custom execution. Preserve the current official Docker
configuration, resource limits, cleanup, and absence of an in-process fallback.
Docker reduces execution risk but is not an absolute security boundary; this
application remains local and single-user.

Lease expiry is not proof that external work has stopped. Recovery does not
terminate external processes. Real process coordination and late-result
behavior require verification as part of the future execution integration.

## Local development commands

From the repository root, using the existing pinned environment:

```bash
source .venv/bin/activate
python -m uvicorn backend.app.main:app --reload
```

In a second terminal:

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

The existing Vite configuration proxies API traffic to the backend. The
default database path is `backend/data/evaluator.sqlite3`; the owner's current
database is at revision 0005 and has no custom evaluation tables. Migration
0006 is required for custom report/lifecycle data. Applying migrations changes
the selected database: use a backup and explicit owner approval before
upgrading the development database. The application does not apply migrations
automatically.
