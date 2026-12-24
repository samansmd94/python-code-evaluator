# Custom execution readiness

The owner evaluates their own Python source locally. Keep v3.0.1 stable until
custom execution works and passes runtime verification. Public and multi-user
execution are outside the current scope.

## Compatibility

The v2 worker calls functions with positional arguments. Empty argument lists
and defaults work through ordinary Python argument binding. Custom snapshots
also contain keyword arguments, which the v2 protocol cannot carry. The
orchestrator prepares both collections and keeps expectations in the backend.

Add a separately versioned worker protocol and adapter supporting both collections.
Preserve the official v2 path, fixed Docker controls and bounded result validation.
Connect the existing lifecycle and orchestration only after real tests pass.
No production custom submission endpoint is currently registered.

## Acceptance

- Verify positional, keyword-only, mixed, defaulted and zero-argument calls,
  nested JSON, explicit null, invalid arguments and mismatched signatures.
- Check timeouts, output limits, cleanup, safe errors and recovery using
  repository-owned fixtures. Lease expiry does not establish process termination.
- Verify saved reports, history, dashboard metrics and official Docker regressions.
- Confirm the owner can submit a custom evaluation, inspect results and reopen
  the saved report through the local interface.

Specialist review is appropriate if changes affect isolation controls or
termination remains uncertain. Public deployment would require a separate
security design and review.

## Existing evidence

Validation, persistence, recovery and report tests use trusted fixtures and
mocked outcomes. The official Docker tests cover v2. Custom runtime behavior
still requires real verification.

## Candidate runtime verification

The separate backend/execution_image_custom image uses the v2 supervisor and
container restrictions with a new argument envelope. The opt-in test
backend/tests/test_custom_execution_runtime.py runs repository-owned source
through the fixed Docker command. Build it with:

    docker build --network=none --pull=false -t python-code-evaluator-custom-execution:3.14.7-v3 backend/execution_image_custom

Run the compatibility test with:

    RUN_CUSTOM_DOCKER_INTEGRATION=1 .venv/bin/python -m pytest -q backend/tests/test_custom_execution_runtime.py

The candidate is not connected to the application. Remaining work includes
an application adapter, submission route and UI connection, followed by
end-to-end failure, cleanup, report and history verification. Review the worker
diff and runtime limits before connecting it.
