# Portfolio presentation notes

This page contains ready-to-adapt project descriptions and screenshot maintenance notes. The platform was introduced in v3.0.0. The proposed v4.0.0 scope includes custom preparation and unified analytics, with custom execution still unavailable.

## Project title

Python Code Evaluator — Docker-Isolated Python Exercise Platform

## Short summary

A local, single-user Python practice platform with a React and TypeScript interface, a FastAPI backend, official exercise suites, Docker-based submitted-code evaluation, saved reports, and database-driven analytics. It also preserves a separate, backward-compatible CLI for trusted project-defined functions.

## Extended portfolio description

Python Code Evaluator brings together an exercise catalog, a code editor, automated tests, and evaluation history in one local application. Users can choose an official exercise and suite, edit Python starter code, and review a structured report with per-case outcomes. The dashboard and history pages use saved SQLite records rather than sample metrics.

The backend validates submissions, selects test inputs from the trusted catalog, and delegates submitted source to a fixed Docker execution path. It compares returned values against backend-held expected values and records the submission lifecycle, including recovery of expired runs without rerunning source. Docker restrictions reduce risk but are not a guarantee of safe hostile-code execution; the application is intended for local, single-user use and has no authentication or multi-user authorization.

The project also retains its original trusted-function evaluator as a separate CLI. Its demonstration JSON files and registry are distinct from the official web catalog.

## Problem addressed

Running small programming exercises often means switching among instructions, an editor, manual test commands, and scattered result notes. This project provides a single learning workflow for selecting an exercise, checking a solution against predefined cases, inspecting results, and revisiting prior attempts. It demonstrates the design choices needed to keep catalog data, execution, result comparison, persistence, and presentation in separate responsibilities.

## Implemented capabilities

- Browse the available web exercises, requirements, examples, and official suites.
- Edit Python starter code in Monaco and run a selected suite.
- Execute submitted code through a fixed Docker runner with bounded resources and no in-process fallback.
- Review run-level status separately from passed, failed, and error test outcomes.
- Save and reopen evaluation reports through paginated history.
- View dashboard activity and exercise summaries calculated from persisted records.
- Persist a `running` evaluation before execution and safely mark expired work as interrupted without rerunning it.
- Use a separate CLI for explicitly registered, trusted local functions.
- Run backend, frontend, and opt-in Docker integration tests.

## Technology stack

- **Python, FastAPI, Pydantic:** backend API, validation, and service orchestration.
- **SQLAlchemy, SQLite, Alembic:** persistence, relationships, and schema migrations.
- **Docker:** isolated execution environment with fixed server-controlled options.
- **React, TypeScript, Vite, Tailwind CSS:** frontend application and styling.
- **Monaco Editor:** Python code editing.
- **pytest, Vitest, Testing Library:** backend and frontend tests.

## Engineering challenges addressed

- Kept the legacy trusted-function CLI separate from untrusted browser submissions.
- Designed a bounded Docker runner and separated worker execution from trusted result validation.
- Kept official expected values in the backend comparison path.
- Added request, execution, and output limits and explicit infrastructure failure reporting.
- Persisted a durable evaluation lifecycle with ownership and lease-checked terminal updates, plus idempotent interruption recovery.
- Distinguished run-level states from recorded per-test outcomes so unavailable pass rates remain unavailable rather than appearing as zero.
- Built analytics using database records and UTC daily buckets while displaying evaluation timestamps in the browser's local timezone.

## Quality assurance

The recorded verification baseline for this project is 130 Python tests, including 10 opt-in real Docker integration tests, and 42 frontend tests. TypeScript validation, the production frontend build, and 20 manual browser checks were also reported as passing. These describe a prior verification run and are not a guarantee for another machine or future revision. See the main [README testing section](../README.md#tests-and-build) for commands and Docker integration requirements.

## Scope and limitations

This is a local, single-user learning and portfolio application. It does not provide authentication, multi-user authorization, public deployment controls, or production-grade hostile-code isolation. Docker is not an absolute security boundary. The project was developed iteratively with AI assistance; the descriptions here make no claim that development was unaided.

## Suggested GitHub repository description

Local Python exercise evaluator with a FastAPI API, React/TypeScript workspace, Docker-based execution, saved reports, and real dashboard analytics.

## Suggested GitHub topics

`python` · `fastapi` · `react` · `typescript` · `docker` · `pytest` · `sqlite` · `code-evaluation` · `monaco-editor` · `full-stack`

## Suggested Upwork portfolio description

### Python Code Evaluator — Full-Stack Learning Platform

Designed and built a local Python exercise platform that connects a React and TypeScript interface to a FastAPI backend. The application includes a browsable exercise catalog, Monaco editor, predefined test suites, Docker-based evaluation, detailed reports, persistent history, and a dashboard calculated from actual SQLite records.

The backend keeps request validation, trusted test data, execution orchestration, result comparison, and persistence in separate layers. Submitted source is delegated to a fixed Docker execution configuration; expected values stay in the backend. A durable run lifecycle records accepted work before execution and recovers overdue runs without rerunning source. The original trusted-function CLI remains available as a separate, backward-compatible path.

**Tools and skills:** Python, FastAPI, Pydantic, SQLAlchemy, Alembic, SQLite, Docker, React, TypeScript, Vite, Tailwind CSS, pytest, Vitest, REST API design, automated testing, data modeling, accessibility, and technical documentation.

This is a local single-user portfolio project, not a public service or a production-grade hostile-code sandbox. See [release readiness](RELEASE_READINESS.md) for the proposed next release.

## Screenshot set

The following six PNGs are genuine captures of the running application and are integrated into the [README Application Showcase](../README.md#application-showcase). The README displays the dashboard as the primary project image and the mobile capture at a constrained width.

| File | Page shown | Capture viewport |
| --- | --- | --- |
| `01-dashboard.png` | Dashboard overview, activity chart, and exercise performance | 1440 × 900 (2× image: 2880 × 1800) |
| `02-exercises.png` | Exercise catalog and function signatures | 1440 × 900 (2× image: 2880 × 1800) |
| `03-code-editor.png` | Exercise requirements, examples, and Python editor | 1440 × 900 (2× image: 2880 × 1800) |
| `04-evaluation-report.png` | Saved evaluation report and recorded case results | 1440 × 900 (2× image: 2880 × 1800) |
| `05-evaluation-history.png` | Saved runs, timestamps, outcomes, and report links | 1440 × 900 (2× image: 2880 × 1800) |
| `06-mobile-dashboard.png` | Responsive dashboard at mobile size | 390 × 844 (2× image: 780 × 1688) |

The captures were visually reviewed for page identity, readable content, visible personal paths or secrets, and developer tools. Existing evaluation records were used; no submissions or database edits were made for these screenshots.

### Maintaining screenshots

When replacing a screenshot, capture the actual running application using the README quick-start instructions. Use a clean browser viewport at the dimensions above, with developer tools hidden, and save the PNG with the same filename under `docs/screenshots/`. Use only existing meaningful records unless a new evaluation has been separately approved. Do not edit the database or fabricate metrics for presentation. Review the new image at normal display size, confirm its relative README path and alt text, and run `git diff --check` before sharing the update.
