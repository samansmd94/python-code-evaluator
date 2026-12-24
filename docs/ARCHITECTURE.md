# Architecture

The application is local and single-user. The proposed v4.0.0 work adds custom preparation and durable custom records alongside the official evaluation path. Custom source execution remains disconnected.

## Custom evaluation and unified views

The Custom Evaluator uses static inspection and raw JSON validation endpoints.
Versioned suites contain ordered arguments, keyword arguments, expected values,
and comparison settings. Legacy positional suites require supplied metadata.
The custom lifecycle service persists independent snapshots in custom tables,
uses a single-running partial unique index and owner/lease conditional updates,
and can recover expired records without executing code. The orchestration service
has been verified with trusted mocked outcomes. No custom submission endpoint
or production execution adapter is registered.

Unified history and analytics project safe summaries from official and custom
tables using kind-scoped IDs. See [unified analytics](MILESTONE_3_UNIFIED_ANALYTICS.md)
for UTC windows, status counts and weighted pass-rate definitions.

## Repository map

| Path | Responsibility |
| --- | --- |
| `evaluator/` | Backward-compatible trusted-function evaluation package and CLI. |
| `exercises/` | Project-defined functions registered for the legacy CLI. |
| `test_cases/` | Demonstration JSON cases used by the legacy CLI. |
| `tests/` | Tests for the legacy evaluator. |
| `backend/app/api.py` | FastAPI catalog, submission, history, report, and analytics routes. |
| `backend/app/schemas.py` | Pydantic request and response contracts. |
| `backend/app/models.py` | SQLAlchemy catalog, submission, evaluation, and per-case entities. |
| `backend/app/services/` | Evaluation, recovery, and dashboard analytics logic. |
| `backend/app/execution/` | Fixed Docker runner, protocol types, and server-owned limits. |
| `backend/migrations/` | Alembic schema revisions. |
| `backend/test_cases/official/` | Official JSON cases used to seed the web catalog. |
| `backend/execution_image/` | Pinned execution image and its trusted worker/supervisor. |
| `backend/tests/` | Backend API, model, migration, service, runner, and optional Docker tests. |
| `frontend/src/api/` | Centralized typed requests to the API. |
| `frontend/src/components/`, `layout/`, `pages/` | Shared UI, application shell, and pages. |
| `frontend/src/types/` | TypeScript API contracts. |

## Runtime responsibilities

The React application presents the exercise catalog, code editor, suite selector, evaluation report, history, About page, and dashboard. The API owns validation, trusted catalog lookup, orchestration, comparison, persistence, and aggregates. SQLite is accessed through SQLAlchemy sessions; Alembic tracks schema revisions. The execution image receives only the bounded source, trusted function name, and official case inputs needed for execution. It does not receive the database connection or expected outputs.

```mermaid
sequenceDiagram
    actor User
    participant UI as React frontend
    participant API as FastAPI
    participant Eval as EvaluationService
    participant DB as SQLite
    participant Runner as DockerRunner
    participant Box as Disposable worker container

    User->>UI: Select exercise and suite; edit Python
    UI->>API: POST /api/submissions (suite slug, source)
    API->>Eval: Validate and resolve trusted suite
    Eval->>DB: Commit Submission + running EvaluationRun
    Eval->>Runner: Source + function name + case inputs
    Runner->>Box: Fixed Docker command and bounded payload
    Box-->>Runner: Structured actual outcomes; stdout/stderr separate
    Runner-->>Eval: Validated per-case executions
    Eval->>Eval: Compare actual results with expected values in backend
    Eval->>DB: Conditional terminal transition + TestResults atomically
    API-->>UI: Evaluation report
    UI->>API: GET /api/evaluations and /api/analytics/dashboard
    API->>DB: Query history or aggregate metrics
    DB-->>API: Persisted records and aggregates
    API-->>UI: History and dashboard data
```

## Catalog and evaluation data

- **Exercise** has a stable slug, title, description, documented function name/signature, difficulty, requirements, and examples.
- **TestSuite** belongs to an exercise and has a stable slug and version.
- **TestCase** belongs to a suite and stores ordered JSON input and expected output. The submission API exposes no operation to change catalog records. Read-only catalog routes do expose official case definitions to clients.
- **Submission** stores source code and foreign keys to its exercise and selected suite.
- **EvaluationRun** has a unique `submission_id`, run status, case counts, nullable success rate, duration, timestamp, safe failure text, and private owner/lease fields.
- **TestResult** stores one recorded case outcome with case number, input and expected-value snapshots, actual value, status, message, and duration.

The unique submission-to-run relationship prevents duplicate reports for a submission. A test result's case foreign key may be null if the source case is later removed; the snapshot remains available in the report history.

## Submission lifecycle and recovery

1. The API body-size middleware bounds a submission request before FastAPI parses JSON. Pydantic rejects malformed or extra fields; source byte limits are checked as well.
2. The service resolves a known suite and its exercise. The function name and test inputs come from that trusted catalog; request fields cannot select a function or modify cases.
3. The service creates a Submission and a `running` EvaluationRun in one short commit. It starts no Docker work while that transaction is open. The running record has no TestResults and a null success rate.
4. The service calls the fixed Docker runner synchronously. The runner enforces the overall deadline, output limits, validates the worker response, and attempts container removal.
5. The backend compares each returned value with its official expected output using the evaluator comparator. The source's reported actual value is treated as untrusted data, not evidence of success.
6. A conditional update using the run ID, `running` status, and matching execution owner saves the terminal status and all TestResults together. A failed transition rolls back the case records. A recovered run cannot be overwritten by late execution.

The configured execution lease is 120 seconds. Recovery runs during application startup and before submission, history, detail, or analytics requests. Expired running rows become `interrupted` with no invented case outcomes; source is retained and code is never rerun. Legacy submissions lacking a run are reconciled only after 180 seconds, with the original submission timestamp copied to the recovered evaluation. Recovery uses conditional updates and the unique relationship so repeated attempts do not create duplicate runs.

Lease expiry means the run is overdue or abandoned. It does not prove the original process has stopped. A long host pause, contention, or a future increase to execution limits could exceed the lease; revisit it if the runtime or deployment model changes.

## Reporting and status semantics

Run statuses and case statuses represent different things:

| Run status | Meaning |
| --- | --- |
| `running` | Accepted and currently within its execution lease. No case outcomes are recorded yet. |
| `completed` | All suite cases produced a report; some cases can still be failed or errors. |
| `invalid_submission` | The source could not be evaluated as the required function (for example, syntax error or missing function). |
| `timed_out` | The whole run exceeded its deadline; synthesized placeholder rows are not treated as confirmed executions. |
| `output_limit` | The overall output limit was exceeded. |
| `infrastructure_error` | Docker or execution infrastructure was unavailable. |
| `internal_error` | An unexpected backend evaluation failure was safely recorded. |
| `interrupted` | Recovery ended an overdue running record without rerunning its source. |

Per-case statuses include `passed`, `failed`, `syntax_error`, `missing_function`, `runtime_error`, `timeout`, and `output_limit`. `success_rate` uses recorded case outcomes and is null when there are none. A completed evaluation may contain failed or error cases; a run-level error is not itself a failed test case.

History lists are newest-first with evaluation ID as a deterministic tie-breaker and contain summaries only. A report detail contains source code and per-case details. The dashboard overview is all-time; its daily activity and exercise breakdown use the selected 7- or 30-day UTC range. Daily buckets are UTC calendar days and are zero-filled. Evaluation timestamps are rendered in the browser's local timezone. System-level errors, active lifecycle states, and whole-run timeouts do not contribute fabricated case outcomes or pass-rate denominators. Recent dashboard activity is bounded to eight entries.

## Legacy CLI boundary

The `evaluator/` CLI and web execution service are separate. The CLI selects explicitly registered trusted local functions, loads files from `test_cases/`, and executes in its own process. The web service loads official suite records from SQLite and delegates submitted source to Docker. Do not use the CLI registry or in-process runner as a fallback for browser submissions.
