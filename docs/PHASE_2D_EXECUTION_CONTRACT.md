# Phase 2D Execution Integration Contract

**Status: compatibility planning only. Custom evaluations are not executable yet.**

This note records the compatibility boundary between the Phase 2B/2C custom
validation foundation and the existing official Docker evaluator. It does not
add an execution endpoint or change the runner, worker, database, or image.

## Existing behavior verified

`CustomEvaluationCreate` and `prepare_custom_evaluation` preserve ordered test
snapshots as `{name, args, kwargs, expected}`. The validator supports empty and
mixed arguments, keyword-only call data, nested JSON values, and explicit
`null` expected values. Static inspection does not execute source.

The official runner currently sends `{case_number, input_data}` entries. The
worker invokes the target as `function(*input_data)`. Its strict `CaseInput`
model rejects extra fields, so the existing protocol does not support custom
keyword arguments. This is a known integration gap; callers must not silently
discard `kwargs` or encode them into positional values.

## Proposed additive custom case protocol

When execution is implemented, the custom protocol should carry only:

```json
{
  "case_index": 1,
  "args": [3],
  "kwargs": {"label": "sample"}
}
```

The trusted worker should validate the envelope and call the selected function
with both argument collections. Official `{case_number, input_data}` behavior
must continue to work unchanged. The custom request's `expected` values,
comparison mode, and tolerance must remain in the backend and must not be sent
to the execution container.

## Result semantics

The existing protocol represents a returned JSON `null` as `status: "returned"`
and `actual: null`. An unavailable actual value uses an error status with
`actual: null`; status distinguishes the cases. A whole-run timeout or
infrastructure failure is represented by a runner exception, not a fabricated
per-case result. The backend must compare only `returned` values using
`evaluator.comparator.compare_results`, passing the configured tolerance for
custom evaluations. Per-case errors remain distinct from run-level failures.

The existing comparator uses exact equality by default and recursive numeric
tolerance for numeric leaves in lists and dictionaries. Booleans are not
treated as numbers in tolerance mode.

## Security requirements for the integration

Custom evaluation must continue through the existing `DockerRunner` boundary:
fixed image and Docker arguments, no network, non-root execution, read-only
root filesystem, restricted temporary storage, dropped capabilities, CPU,
memory, PID, wall-time, input, and output limits, strict response validation,
and container cleanup. The expected values remain backend-only, and no
in-process fallback is permitted. Docker isolation reduces risk but is not an
absolute security boundary; the project remains local and single-user.

The current 512 KiB custom HTTP request cap, 32 KiB UTF-8 source limit, 256 KiB
canonical database snapshot cap, and 16 KiB per-case argument cap remain
separate limits. The worker's current per-case input cap is 64 KiB and the
outer runner payload cap is 1 MiB; the integrated serializer must remain within
those bounds for all accepted requests.

## Execution image compatibility policy

The existing `python-code-evaluator-execution:3.14.7-v2` image is the official
positional-protocol compatibility baseline. Do not overwrite that tag when the
worker protocol changes. A reviewed protocol extension that supports custom
keyword arguments should receive a new versioned tag, such as
`python-code-evaluator-execution:3.14.7-v3`; update server configuration, Docker
integration tests, and CI's image build together. Keep the pinned base-image
digest and all existing restrictions. Image rebuilding and any deployment
change are separate from this compatibility-test stage.

## Remaining implementation review points

- Validate `args` as an array and `kwargs` as an object at every process
  boundary; reject malformed and oversized data.
- Use stable case indexes and require a complete, unique result set.
- Keep expected values and comparison settings out of worker payloads.
- Compare returned values in the backend and persist result rows atomically
  with the owner-conditional terminal lifecycle transition.
- Preserve the custom snapshot and use custom-specific result/report schemas;
  official foreign keys and API response shapes remain unchanged.
- Recover expired custom leases before acquiring the one active custom slot;
  handle the partial unique-index race as a conflict without masking unrelated
  database errors.
- Add real Docker tests for positional, keyword-only, mixed, zero-argument,
  defaulted, and null-valued calls, plus security, timeout, output, malformed
  protocol, and cleanup cases.

The focused compatibility tests exercise existing schemas and primitives and
document the current positional-only runner boundary. They do not prove that
custom execution has been implemented or that future worker behavior is secure.
