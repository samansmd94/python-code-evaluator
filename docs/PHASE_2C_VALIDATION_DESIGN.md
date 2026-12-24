# Phase 2C: Source and Test Case Validation

**Status: implemented validation foundation; custom evaluation remains under development.**

Phase 2C adds bounded validation without adding custom execution, persistence, history,
or frontend behavior. Both new API operations are validation-only and never write to
the database or execute source code.

## Static source inspection

`POST /api/custom-evaluations/inspect` accepts a JSON object with `source_code` and an
optional `original_filename`. The response reports whether Python syntax is valid,
the supported top-level synchronous function candidates, parameter metadata, and a
bounded syntax or complexity diagnostic. `syntax_valid` is `null` when the source
could not be assessed because it exceeded parser complexity limits. The server parses
with `ast`; it does not
import the source, evaluate decorators, annotations or default expressions, or invoke
any submitted code. A function's normalized signature is presentation metadata, not
a runtime guarantee. Duplicate top-level names are marked ambiguous. Async functions,
generators and class methods are reported as unsupported targets.

One leading UTF-8 BOM is removed from the source snapshot. Source is limited to 32
KiB as UTF-8 bytes, including the BOM as received. Original filenames are metadata
only: they must be simple `.py` filenames without a directory path and are never
opened or stored as files.

AST parsing limits the source size and then bounds tree node count and nesting depth.
Static inspection is not a security guarantee and does not make submitted code safe
to execute. Execution, when implemented, must use the existing isolated execution
boundary.

Example response:

```json
{
  "syntax_valid": true,
  "bom_removed": false,
  "functions": [
    {
      "name": "add",
      "signature": "add(a: int, b: int = 0) -> int",
      "parameters": [
        { "name": "a", "kind": "positional_or_keyword", "annotation": "int", "default_expression": null },
        { "name": "b", "kind": "positional_or_keyword", "annotation": "int", "default_expression": "0" }
      ],
      "ambiguous": false
    }
  ],
  "unsupported_targets": [],
  "diagnostic": null
}
```

Syntax errors return HTTP 200 with `syntax_valid: false` and a bounded diagnostic;
complexity limits return `syntax_valid: null`. Invalid request fields return 422,
and source exceeding its byte limit returns 413.

## Test suite validation

`POST /api/custom-evaluations/test-suites/validate` accepts raw UTF-8 JSON. The
versioned format is:

```json
{
  "format": "python-code-evaluator.test-suite",
  "version": 1,
  "name": "Arithmetic checks",
  "function_name": "add",
  "comparison": { "mode": "exact" },
  "test_cases": [
    { "name": "positive values", "args": [2, 3], "kwargs": {}, "expected": 5 }
  ]
}
```

`comparison` may be omitted and defaults to exact equality. Tolerance mode requires a
finite, non-negative `tolerance`; exact mode forbids one. Zero tolerance is valid.
Expected output is required, while JSON `null` is a valid explicit expected value.
Cases support positional `args`, keyword `kwargs`, and JSON-compatible nested values.

For compatibility, the validator also accepts the legacy list of
`{"input": [...], "expected": ...}` cases. Because that format contains no suite or
target metadata, callers must supply `suite_name` and `function_name` query
parameters. Legacy items are translated to named cases with empty keyword arguments
and exact comparison. The legacy CLI loader and its existing files are unchanged.

Imports reject duplicate object keys, non-standard NaN/Infinity constants, unknown
fields, invalid UTF-8, invalid case structures, and invalid or excessive data. The
validator returns the canonical versioned schema and does not save or run it. Export
serialization is stable UTF-8 JSON; the database snapshot budget is measured using
the SQLAlchemy/SQLite JSON encoding so it agrees with the Phase 2B constraint.

The endpoint returns the validated versioned document, or a 422 response with a
bounded `detail` describing the first invalid field. A raw document over its file
limit returns 413. Neither endpoint stores data or contacts the evaluation service.

## Limits

| Data | Limit | Enforcement |
| --- | ---: | --- |
| HTTP submission body (existing official route) | 256 KiB | ASGI middleware, streamed before JSON parsing |
| Source inspection request body | 256 KiB | ASGI middleware |
| Test suite validation request body | 512 KiB | ASGI middleware |
| Source code | 32 KiB UTF-8 bytes | Source validator and Phase 2B database constraint |
| Imported suite document | 256 KiB raw UTF-8 bytes | Validator after bounded request read |
| Cases per suite | 1–50 | Pydantic validation and Phase 2B database constraint |
| Case name / evaluation name | 100 / 150 characters | Pydantic validation and database constraints where persisted |
| Combined serialized args and kwargs per case | 16 KiB | Application validator and Phase 2B database constraint |
| Serialized expected value | 8 KiB | Application validator and Phase 2B database constraint |
| JSON nesting | 20 value levels | Iterative application validation |
| AST nodes / AST depth | 10,000 / 100 | Iterative application validation after parsing |

The 512 KiB test-suite HTTP budget is a transport cap, not permission to import a
512 KiB file. The raw suite document remains capped at 256 KiB. Request byte limits
are enforced while streaming and do not rely only on `Content-Length`.
The same 512 KiB limit is reserved for the future custom evaluation request path;
that execution route is not implemented in Phase 2C.

## Future custom evaluation request preparation

The typed `CustomEvaluationCreate` schema and `prepare_custom_evaluation` service
provide the validation boundary for Phase 2D. They require a selected, unique,
supported function and preserve source, signature, comparison options and ordered
case definitions as a prepared snapshot. This phase does not create evaluation rows,
accept execution requests, modify official evaluation routes, or add function
execution.

Execution orchestration, custom persistence, lifecycle recovery and history are
deferred. The custom evaluator must continue to use the established isolated Docker
execution boundary; static parsing is not a substitute for execution isolation.
