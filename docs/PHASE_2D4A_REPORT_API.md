# Phase 2D.4A: Custom Evaluation Report API

This document describes the read-only custom report endpoint. Custom evaluation
submission and execution are not exposed by this stage.

## Endpoint

`GET /api/custom-evaluations/{custom_evaluation_id}`

The path identifier is a positive integer in the custom-evaluation namespace.
It is independent of the integer identifiers used by official evaluations.

- `200 OK`: returns the saved custom evaluation report.
- `404 Not Found`: no custom evaluation exists for the identifier.
- `422 Unprocessable Entity`: the identifier is not a valid positive integer.

The endpoint performs a report query only. It does not create, execute, recover,
or transition an evaluation. It uses the existing database session dependency
and does not commit changes.

## Public response

The response is explicitly serialized using `CustomEvaluationRead`; it is not
an unrestricted ORM serialization. It includes the saved source and function
snapshot, comparison configuration, full ordered test-suite snapshot, current
lifecycle status and counts, nullable success rate, safe run-level message,
timestamps, and ordered recorded case results. A returned JSON `null` remains
distinguishable from an unavailable result through the case status.

Example (abridged):

```json
{
  "id": 12,
  "kind": "custom",
  "name": "My evaluation",
  "original_filename": "solution.py",
  "source_code": "def calculate(value):\n    return value * 2\n",
  "function_name": "calculate",
  "function_signature": "calculate(value)",
  "comparison_mode": "exact",
  "tolerance": null,
  "test_cases_snapshot": [
    {"name": "double two", "args": [2], "kwargs": {}, "expected": 4}
  ],
  "planned_test_count": 1,
  "status": "completed",
  "total_tests": 1,
  "passed_tests": 1,
  "failed_tests": 0,
  "error_tests": 0,
  "success_rate": 100.0,
  "duration_ms": 8,
  "failure_message": null,
  "created_at": "2026-12-14T10:00:00Z",
  "completed_at": "2026-12-14T10:00:01Z",
  "test_results": [
    {
      "id": 31,
      "case_index": 1,
      "case_name": "double two",
      "args_snapshot": [2],
      "kwargs_snapshot": {},
      "expected_output": 4,
      "actual_output": 4,
      "status": "passed",
      "error_message": null,
      "duration_ms": 8
    }
  ]
}
```

Supported status values follow the custom evaluation model and include
`running`, `completed`, `invalid_submission`, `timed_out`, `output_limit`,
`infrastructure_error`, `internal_error`, and `interrupted`. A running or
run-level failed evaluation with no recorded case outcomes has zero recorded
tests and a `null` success rate. The report does not fabricate individual test
results for those states.

## Private data and scope

Execution owner tokens, lease expiration metadata, database connection data,
Docker configuration, and raw internal exceptions are excluded. The response
may include safe evaluator messages and the user's own stored source and test
definitions. This is a local, single-user API and does not provide
authentication or authorization.

The endpoint does not execute source code. Any future custom execution remains
subject to the existing isolated execution boundary and requires separate
implementation and review. Docker isolation reduces risk but is not an absolute
security boundary.
