# Proposed v4.0.0 release

## Status

The proposed scope includes custom source and suite preparation, durable custom
record management, report retrieval, unified history and analytics, and the
development launcher. The production custom submission endpoint and execution
adapter are unavailable. The v2 image supports the official positional contract.
Mocked lifecycle tests do not establish custom execution compatibility.

The full custom execution release remains blocked until an independently reviewed
execution design supports positional and keyword arguments, validates the result
protocol, and passes real isolated integration tests. Any worker or image changes
require separate approval and versioning. The existing v2 image must remain intact.

## Security review scope

Source inspection parses bounded ASTs without executing expressions. Source is
limited to 32 KiB of UTF-8. Raw suite imports and canonical snapshots are each
limited to 256 KiB, with up to 50 cases, bounded values and nesting. Inspection
and future submission have separate HTTP body limits. Filenames are validated
as metadata and are never opened as paths.

The official runner retains the fixed restrictions described in [Security](SECURITY.md).
Expected values stay in the backend comparison path. Custom report APIs expose
saved source and test snapshots to the local user, while ownership and lease
metadata remain private. Report access has no authentication. Run-level errors
must remain safe and must not invent case outcomes.

Lifecycle writes use short transactions and conditional owner/status updates.
Lease expiry permits recovery of a database record without proving external
work stopped. Recovery does not execute source. The launcher binds to loopback
and does not migrate the database. Docker is not an absolute security boundary.
This source review is not an independent security assessment. Public deployment
and multi-user authorization remain outside scope.

## Proposed release notes

**Python Code Evaluator v4.0.0 — Custom Evaluation Preparation and Unified Analytics**

- Prepare Python source and custom test cases in Monaco, inspect supported
  functions, and validate exact or tolerance comparison settings.
- Import versioned or legacy positional JSON suites and export validated suites.
- Store custom snapshots and results through the internal lifecycle foundation,
  with lease-based recovery and read-only report retrieval.
- Browse official and custom reports in unified history and view weighted
  dashboard metrics with date and type filters.
- Launch both development servers with `./start.sh`. Overlapping dashboard
  and catalog reads are shared during React remounts.
- Retain official Docker evaluation and the trusted legacy CLI.

Custom execution is unavailable in this proposed scope. The app remains local
and single-user. Verify hosted CI on the final approved commit before publication.

## Version preparation

The current version is 3.0.1 in `backend/app/main.py`, `frontend/package.json`,
and `frontend/src/pages/AboutPage.tsx`. Update these together if the owner
approves the proposed release scope. Check current-version references in README,
CHANGELOG, the case study, portfolio and architecture documents at that time.
Keep historical versions, migration revisions, runtime pins, and dependency
versions unchanged. No release tag or publication is created by preparation.

## Owner acceptance

- Start with `./start.sh`, confirm both loopback URLs, then stop with Ctrl+C.
- Validate a custom source and suite, import and export JSON, and confirm the
  execution-unavailable notice.
- Review official and saved custom reports, history filters, and dashboard
  ranges at desktop and mobile widths.
- Run the Python, Docker, frontend, TypeScript and build checks in
  [Development](DEVELOPMENT.md). Verify backup and migration status before any
  owner-approved database upgrade.
- Review the final diff and hosted CI. Obtain independent execution security
  review before enabling custom execution.

## Future work

Prioritize independent review of the proposed execution protocol and resource
boundaries, followed by a separately versioned image and real compatibility
tests if approved. Enable the submission endpoint only after those checks pass.
Public deployment and multi-user support require a separate design.
