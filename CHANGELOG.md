# Changelog

This file summarizes changes evidenced by the repository's tagged history and current implementation. No release dates are stated because no dates have been verified here.

## v4.0.0 — Proposed

- Added static Python function inspection and custom test-suite preparation, including versioned and legacy JSON import and validated export.
- Added durable custom evaluation snapshots, lifecycle recovery, and saved report retrieval. Custom execution remains disabled pending independent security review and execution compatibility verification.
- Added unified official/custom history, filtering, and dashboard analytics.
- Added a local development launcher with readiness checks and managed shutdown.
- Shared overlapping dashboard and catalog reads during React remounts.

The proposed release requires owner approval. No v4.0.0 release or tag is implied.

## v3.0.1 — Unreleased

Maintenance release preparation; no application functionality changes. No release date is stated.

- Added GitHub Actions verification for Python, frontend, and required real Docker integration tests.
- Pinned the tested Python, Node.js, and pnpm versions and constrained Python dependencies to the verified development environment.
- Improved development and setup documentation and added a dynamic CI status badge.

### Verification recorded for release preparation

- 120 Python backend and legacy CLI tests passed; all 10 real Docker integration tests passed in a separate run; 42 frontend tests passed (172 tests across separate runs).
- TypeScript validation, the production frontend build, database migration verification, and the legacy CLI smoke test passed.
- GitHub Actions workflow run #1 passed for commit `4eab05a` in 57 seconds.
- The final release-preparation commit must also pass hosted CI before v3.0.1 is published.

## v3.0.0 — Tagged source version

The v3.0.0 source tag points to commit `6105213`. A source tag does not by itself establish whether a formal GitHub Release was published. No release date is stated.

- Added a FastAPI service with a SQLite-backed exercise and official test-suite catalog.
- Added a React and TypeScript frontend with exercise browsing, Monaco editing, suite selection, evaluation reports, history, About information, and database-backed dashboard analytics.
- Added Docker-based execution of submitted source using a fixed image and resource restrictions, with separated trusted result handling and backend-side comparison.
- Added persisted submissions, evaluation runs, and per-case results; nullable rates for unavailable outcomes; durable running/interrupted lifecycle and conservative recovery without rerunning source.
- Added Alembic migrations through `0005_durable_evaluation_lifecycle`.
- Preserved the trusted-function CLI and its demonstration data separately from official web test cases.
- Added backend and frontend tests and accessibility notes.
- Adopted the MIT License for the project.

### Verified release checks

- 130 Python tests passed, including all 10 real Docker integration tests.
- 42 frontend tests passed; 172 tests total with zero failures and zero skips.
- TypeScript compilation and the production frontend build passed.
- Database migration 0005 and the legacy CLI smoke test were verified.
- All 20 final manual browser checks passed.
- The non-blocking Starlette/httpx deprecation warning remains.

## v2.0.0

Published in the repository as tag `v2.0.0`.

- Added registry-based CLI function selection.
- Strengthened JSON test-case validation and error reporting.
- Added exact comparison with optional numeric tolerance and recursive structured-value comparison.
- Added structured per-test reports, summaries, and JSON output.
- Expanded automated tests and user documentation while preserving trusted local execution semantics.

## v1.0.0

Published in the repository as tag `v1.0.0`.

- Established the original evaluator for trusted, project-defined Python functions and JSON test cases.
- Included execution, result comparison, reporting, sample exercises, and automated tests.

The v1.0.0 and v2.0.0 summaries are based on the tagged project content and history. No release dates are stated because none have been verified.
