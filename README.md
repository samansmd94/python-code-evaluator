# Python Code Evaluator

[![CI](https://github.com/samansmd94/python-code-evaluator/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/samansmd94/python-code-evaluator/actions/workflows/ci.yml?query=branch%3Amain)

Python Code Evaluator is a local, single-user platform for practicing Python exercises and reviewing structured test results. It combines a trusted-function CLI with a browser-based exercise catalog, Docker-based official evaluation, saved reports, and database-backed analytics. The Custom Evaluator adds source and test-suite preparation.

> **Release status:** v4.0.0 is proposed. Custom execution is unavailable pending independent security review and verified execution compatibility. The existing application version remains 3.0.1.

![Python Code Evaluator dashboard showing database-backed evaluation totals, activity trends, and exercise performance](docs/screenshots/01-dashboard.png)

*Dashboard overview using saved evaluation records, with activity and exercise performance for the selected date range.*

## Features

- Browse the source-controlled exercise and official test-suite catalog.
- Edit Python starter code in Monaco and synchronously run the selected suite.
- Execute submitted code through a fixed Docker configuration; the API never falls back to running it in-process.
- Review per-case outcomes, run-level status, and saved evaluation reports.
- Browse and filter evaluation history, then reopen a report.
- Prepare custom source and positional/keyword test cases, inspect functions statically, and validate or export versioned JSON suites. Legacy positional JSON imports are also supported.
- Browse official and custom reports in unified history and compare their recorded outcomes on the dashboard.
- View real database-backed activity, exercise breakdown, and recent evaluations.
- Recover expired running evaluations as interrupted without rerunning submitted code.
- Use a responsive React interface with documented accessibility improvements.
- Continue using the backward-compatible CLI for trusted, project-defined functions.

## Technology

| Area | Technologies | Responsibility |
| --- | --- | --- |
| Legacy evaluator | Python standard library | Trusted local function execution, JSON loading, comparison, reports, and CLI. |
| Backend | FastAPI, Pydantic, SQLAlchemy, Alembic, SQLite | Catalog and evaluation APIs, validation, persistence, migrations, and analytics. |
| Isolated execution | Docker, pinned Python 3.14.7 base image | Runs submitted functions using fixed resource and container restrictions. |
| Frontend | React, TypeScript, Vite, Tailwind CSS, React Router, Monaco, Lucide React | Exercise workspace, code editor, reports, history, and dashboard. |
| Tests | pytest, Vitest, Testing Library | Python unit/API/integration coverage and frontend component behavior. |

## Architecture

```mermaid
flowchart LR
    Browser[React frontend]
    API[FastAPI API]
    Catalog[Official exercise and suite catalog]
    Service[Evaluation service]
    Runner[Fixed Docker runner]
    Worker[Disposable execution container]
    DB[(SQLite and SQLAlchemy)]
    Reports[Evaluation reports]
    Views[History and dashboard analytics]

    Browser -->|catalog, validation, history, analytics requests| API
    API --> Catalog
    Catalog --> DB
    API --> Service
    API -->|custom validation and saved reports| DB
    Service -->|trusted suite inputs and source| Runner
    Runner --> Worker
    Worker -->|per-case actual results| Runner
    Service -->|compare against backend-held expected values| Reports
    Reports --> DB
    DB --> Views
    Views --> API
    API --> Browser
```

The legacy CLI under `evaluator/` is a separate path. It calls only registered, trusted local functions and is not used to execute browser submissions. See [Architecture](docs/ARCHITECTURE.md) for data flow and persistence details and [Security](docs/SECURITY.md) for execution limits and remaining risks.

## Quick start

### Prerequisites

- Python 3.14.7 is the tested development version and matches the execution image's Python version. `.python-version` records this project version; no broader host-Python compatibility range is claimed.
- Node.js 24.22.3 and pnpm 11.25.0 are the tested frontend tool versions. `.nvmrc` and `frontend/package.json` record these versions; no broader Node.js range is claimed.
- Docker Desktop or a compatible Docker Engine must be running to evaluate browser submissions.
- Git.

For frontend development, select the Node version from the repository root with `nvm install` and `nvm use` when using nvm. With another Node version manager, install the exact version in `.nvmrc`. Install the pinned pnpm version with `npm install --global pnpm@11.25.0`, then check `node --version` and `pnpm --version`.

### Install Python dependencies and prepare the database

Run from the repository root:

```bash
git clone https://github.com/samansmd94/python-code-evaluator.git
cd python-code-evaluator
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt -c requirements.lock
alembic -c backend/alembic.ini upgrade head
```

The default database is `backend/data/evaluator.sqlite3`. Applying migrations creates or updates that database. The application seeds the three managed web exercises and their official cases at startup. Do not point this setup at a database you need to preserve unless you have reviewed and backed it up.

To select another SQLite database, set `DATABASE_URL` before migration and startup. Example:

```bash
export DATABASE_URL="sqlite:////absolute/path/to/evaluator.sqlite3"
alembic -c backend/alembic.ini upgrade head
```

### Build the fixed execution image

From the repository root, with Docker running:

```bash
docker build -f backend/execution_image/Dockerfile \
  -t python-code-evaluator-execution:3.14.7-v2 backend/execution_image
```

The tag is the one configured by the backend. The Dockerfile pins its Python 3.14.7 slim Bookworm base by digest. The application does not pull or substitute another execution image.

### Start the backend and frontend

After installing the frontend dependencies, start both development servers from
the repository root.

```bash
cd frontend
pnpm install --frozen-lockfile
cd ..
./start.sh
```

The launcher uses `.venv/bin/python`, checks the pinned Node.js and pnpm
versions, and starts both servers with reload enabled. It does not install
dependencies or run migrations. Press Ctrl+C to stop both servers. Use
`./start.sh --open` to open the app in your browser after startup.

For troubleshooting, run the servers separately. From the repository root in
one terminal

```bash
.venv/bin/python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

In a second terminal, from the repository root

```bash
cd frontend
pnpm dev --host 127.0.0.1 --port 5173 --strictPort
```

Open <http://localhost:5173>. The API and interactive OpenAPI documentation are at <http://127.0.0.1:8000> and <http://127.0.0.1:8000/docs>.

The Vite development server proxies `/api` and `/health` to port 8000. The default `VITE_API_BASE_URL` is empty. For a separate API origin, copy `frontend/.env.example` to `frontend/.env.local`, set `VITE_API_BASE_URL` to the API base ending in `/api`, and set backend `CORS_ORIGINS` to the exact frontend origin. CORS is off unless configured. See [Development](docs/DEVELOPMENT.md) for environment details.

## Example workflow

1. Open **Exercises** and choose an exercise.
2. Read the function signature and requirements, choose an available suite, and edit the starter code.
3. Select **Run Tests**. The backend looks up the official function and cases, then sends the bounded source and inputs to the fixed Docker runner.
4. Review passed, failed, and error outcomes and the run-level status in the report.
5. Return to **Evaluation History** to filter and reopen saved evaluations.
6. Open **Dashboard** to see metrics calculated from stored evaluation records.

Official submission is synchronous. A response may be `503` if Docker or the configured image is unavailable. The Custom Evaluator supports validation and import/export, and can display saved custom reports. Its execution action is unavailable. Static inspection does not establish that code is safe or executable.

## Custom test suites

The editor accepts versioned JSON such as

```json
{
  "format": "python-code-evaluator.test-suite",
  "version": 1,
  "name": "Arithmetic",
  "function_name": "add",
  "comparison": { "mode": "exact" },
  "test_cases": [
    { "name": "positive", "args": [2, 3], "kwargs": {}, "expected": 5 }
  ]
}
```

Legacy imports contain a list of `{"input": [...], "expected": ...}` cases and require a suite name and function name. Numeric tolerance requires a finite nonnegative value. See [validation details](docs/PHASE_2C_VALIDATION_DESIGN.md).

## API overview

All application API routes use the `/api` prefix. The catalog has read-only endpoints; there is no API route for changing official suites or cases.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/exercises` | List exercises. |
| `GET` | `/api/exercises/{exercise_slug}` | Read exercise details. |
| `GET` | `/api/exercises/{exercise_slug}/test-suites` | List suites for an exercise. |
| `GET` | `/api/test-suites` | List suites, optionally filtered by `exercise_slug`. |
| `GET` | `/api/test-suites/{suite_slug}` | Read suite metadata and case count. |
| `GET` | `/api/test-suites/{suite_slug}/test-cases` | Read official cases. |
| `POST` | `/api/submissions` | Evaluate source against a known suite. |
| `GET` | `/api/evaluations` | Paginated summary history; optional `exercise_slug`. |
| `GET` | `/api/evaluations/{evaluation_id}` | Read a saved detailed report. |
| `GET` | `/api/analytics/dashboard?range=7d` | Read database-backed dashboard metrics (`7d` or `30d`). |
| `POST` | `/api/custom-evaluations/inspect` | Inspect source without executing it. |
| `POST` | `/api/custom-evaluations/test-suites/validate` | Validate a raw JSON suite. |
| `GET` | `/api/custom-evaluations/{custom_evaluation_id}` | Read a saved custom report. |
| `GET` | `/api/evaluation-history` | Filter and page unified history. |
| `GET` | `/api/analytics/unified-dashboard` | Read unified metrics by range and kind. |

The submission body takes `test_suite_slug` and `source_code`. It does not accept a function name, expected values, Docker settings, or custom cases. See the API docs at `/docs` for schemas and response details.

## Legacy CLI

The CLI remains for registered trusted local functions. Its demonstration JSON files in `test_cases/` are separate from the corrected official web catalog in `backend/test_cases/official/`.

```bash
python -m evaluator --help
python -m evaluator run --function greet --tests test_cases/greeting.json
python -m evaluator run --function divide --tests test_cases/division.json --tolerance 0.000001
```

The CLI evaluates trusted functions in the current Python process. Do not use it for arbitrary submitted code. The legacy evaluator package's runtime code uses only the Python standard library; the full application has additional dependencies.

## Tests and build

From the repository root, run the complete Python suite (including `tests/` and `backend/tests/`):

```bash
python -m pytest -q
```

Real Docker integration tests are opt-in and require the image above and a running Docker daemon:

```bash
RUN_DOCKER_INTEGRATION=1 python -m pytest -q backend/tests/test_docker_integration.py
```

Without the variable, those integration tests are skipped. Normal Python tests use mocks/fakes for Docker and do not require a Docker daemon.

From `frontend/`, run the frontend tests and production build (the build script also runs TypeScript project checks):

```bash
pnpm test
pnpm build
```

The latest reported local development verification completed with **290 ordinary Python tests passed**, **10 official Docker integration tests passed**, **1 custom Docker compatibility test passed covering nine cases**, and **58 frontend tests passed** (**359 total**). The 11 opt-in Docker tests were skipped during the ordinary Python run and executed separately.

TypeScript validation, the production frontend build, database integrity checks at migration 0006, legacy CLI smoke tests, and launcher verification also passed. A non-blocking Starlette/httpx deprecation warning remains. These are historical local verification results, not a guarantee for future changes or other environments. Custom runtime compatibility has been verified with trusted fixtures, but application integration remains pending.

GitHub Actions runs the legacy/backend Python suite, real Docker integration tests, and frontend tests, TypeScript validation, and production build on pushes and pull requests to `main`, as well as manual dispatch. View current results from the [CI workflow](https://github.com/samansmd94/python-code-evaluator/actions/workflows/ci.yml). The Docker job fails if the daemon is unavailable or the opt-in integration tests are skipped. The Python `requirements.lock` constraints and frontend frozen lockfile hold dependency versions to the checked development environment. The baseline above is historical local verification; the badge reports hosted workflow status.

## Security and limits

Python Code Evaluator is designed for local, single-user practice with trusted, owner-authored Python code.

Official evaluations use disposable Docker containers with disabled network access, a non-root user, a read-only root filesystem, bounded temporary storage, resource limits, execution deadlines, and cleanup controls. Expected values remain in the backend comparison path.

These safeguards reduce runtime risks but do not make Docker an absolute security boundary. Custom execution integration remains pending.

Authentication, multi-user authorization, and public deployment controls are outside the current scope. Do not expose this application as a public code-running service.

See [Security](docs/SECURITY.md) for the complete operating model and limitations. The legacy CLI runs trusted registered functions in-process and has a different security model.

## Application Showcase

### Exercise catalog

![Exercise catalog displaying the three available exercises, difficulty labels, and function signatures](docs/screenshots/02-exercises.png)

*Browse the available exercises and review their requirements before opening a workspace.*

### Interactive Python editor

![Exercise workspace with requirements, examples, Python starter code in Monaco, and the Run Tests action](docs/screenshots/03-code-editor.png)

*Read the exercise guidance beside the editor, then run the selected official test suite.*

### Evaluation report

![Saved evaluation report showing completed status, test counts, duration, and individual passing cases](docs/screenshots/04-evaluation-report.png)

*Inspect a saved report with run status and individual recorded outcomes.*

### Persistent evaluation history

![Evaluation history page showing real saved runs, timestamps, statuses, outcome counts, and report links](docs/screenshots/05-evaluation-history.png)

*Search, filter, sort, and reopen saved evaluations using the unified history interface, including attempts with unavailable results.*

### Custom Evaluator

![Custom Python workspace with source upload and Monaco editor](docs/screenshots/07-custom-evaluator.png)

*Prepare Python functions, inspect function signatures, configure custom JSON test cases, and select comparison settings. Custom execution integration remains pending.*

### Mobile dashboard

<p align="center">
  <img src="docs/screenshots/06-mobile-dashboard.png" alt="Responsive mobile dashboard with evaluation summary cards and activity chart" width="320">
</p>

*The responsive dashboard adapts to mobile screens while preserving evaluation statistics, filters, and activity charts.*

For screenshot capture details and portfolio descriptions, see [Portfolio presentation notes](docs/PORTFOLIO.md).

## Project evolution

- **v1.0.0:** the original trusted local-function evaluator and pytest-based project, recorded by the `v1.0.0` tag.
- **v2.0.0:** the trusted evaluator's registry-based CLI, stronger JSON validation, comparison options, reporting, and documentation, recorded by the `v2.0.0` tag.
- **v3.0.0:** introduced the full-stack platform with the FastAPI catalog, Docker-isolated submissions, durable reports and recovery, evaluation history, dashboard analytics, and React/TypeScript frontend.
- **v3.0.1:** maintenance update with continuous integration and pinned development tooling.
- **v4.0.0 (proposed):** custom preparation, durable custom records, unified history and analytics, and the development launcher. Custom execution remains pending.

See [CHANGELOG.md](CHANGELOG.md) for the feature summary and [Development](docs/DEVELOPMENT.md) for contributor commands. Accessibility notes are in [frontend/ACCESSIBILITY.md](frontend/ACCESSIBILITY.md).

## Documentation

- [Professional Project Case Study](docs/CASE_STUDY.md) — Project objectives, architecture, technical challenges, development approach, and results.
- [Unified analytics](docs/MILESTONE_3_UNIFIED_ANALYTICS.md) — Metric definitions and history filters.
- [Release readiness](docs/RELEASE_READINESS.md) — Proposed release notes, verification scope, and remaining security work.

## License

Python Code Evaluator's own code and documentation are licensed under the [MIT License](LICENSE). Third-party dependencies remain under their respective licenses; retain their notices when redistributing those packages or a bundled application build.
