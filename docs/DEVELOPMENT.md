# Development guide

Python 3.14.7, Node.js 24.22.3, and pnpm 11.25.0 are the tested development versions recorded in `.python-version`, `.nvmrc`, and `frontend/package.json`. These pins describe the tested environment. Custom execution remains unavailable; see [release readiness](RELEASE_READINESS.md).

## Setup

From a fresh clone:

```bash
git clone https://github.com/samansmd94/python-code-evaluator.git
cd python-code-evaluator
python3 --version  # use Python 3.14.7, recorded in .python-version
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt -c requirements.lock
alembic -c backend/alembic.ini upgrade head
```

The legacy evaluator package itself uses only the Python standard library at runtime. Root `requirements.txt` contains the direct backend and test dependencies (FastAPI, Uvicorn, SQLAlchemy, Alembic, HTTPX, and pytest); `requirements.lock` constrains the full resolved Python environment to the versions in the verified development environment.

For frontend work, use the Node version from `.nvmrc` (with nvm: `nvm install` then `nvm use`) and install the pinned pnpm version with `npm install --global pnpm@11.25.0`. Confirm the versions with `node --version` and `pnpm --version` before installing packages.

## Database and environment

- The default SQLite database path is `backend/data/evaluator.sqlite3`.
- `DATABASE_URL` overrides the URL used by both Alembic and the app. Set it in the shell before running migration commands and the backend.
- `CORS_ORIGINS` is a comma-separated list of exact origins. CORS middleware is only enabled when one or more origins are provided. Keep it unset for the default local Vite proxy.
- `frontend/.env.example` documents `VITE_API_BASE_URL`. The blank default uses the Vite `/api` proxy in development and supports a same-origin deployment proxy. For another origin, use a local `.env.local` and configure matching backend CORS.
- At app startup, catalog seeding synchronizes three managed web exercises and their official JSON test cases. This seeding is idempotent.

## Run locally

Build the fixed Docker image once from the repository root with Docker running:

```bash
docker build -f backend/execution_image/Dockerfile \
  -t python-code-evaluator-execution:3.14.7-v2 backend/execution_image
```

After migration and frontend dependency installation, start both servers from
the repository root

```bash
cd frontend
pnpm install --frozen-lockfile
cd ..
./start.sh
```

The launcher checks the pinned versions and uses the existing virtual
environment. It can find Homebrew Node.js and the Codex pnpm fallback when
available. It never installs dependencies or applies migrations. It checks ports
8000 and 5173 before starting and stops its own processes on Ctrl+C or startup
failure. Use `./start.sh --open` to open the browser after readiness checks.

For troubleshooting, start the backend from the root in one terminal

```bash
.venv/bin/python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

In a second terminal, from the root

```bash
cd frontend
pnpm dev --host 127.0.0.1 --port 5173 --strictPort
```

The Vite config proxies `/api` and `/health` to `http://127.0.0.1:8000`. The app is served at `http://localhost:5173`; FastAPI's OpenAPI UI is at `http://127.0.0.1:8000/docs`.

### Frontend commands

Run from `frontend/`:

```bash
pnpm test
pnpm build
pnpm preview
```

`pnpm build` runs `tsc -b` before Vite's production build. `pnpm test` runs Vitest. `frontend/package.json` pins the package manager to pnpm 11.25.0 and records the tested Node.js version. Use the checked-in lockfile with `pnpm install --frozen-lockfile`.

## Tests

From the project root:

```bash
python -m pytest -q
```

This discovers both root `tests/` and `backend/tests/`. Regular unit and API tests mock Docker interactions. The real-container tests are opt-in:

```bash
RUN_DOCKER_INTEGRATION=1 python -m pytest -q backend/tests/test_docker_integration.py
```

They require a running Docker daemon and the fixed image built with the exact tag above. If the opt-in variable is absent, pytest marks those tests skipped; do not interpret a skipped integration run as Docker verification.

GitHub Actions runs three independent jobs on pushes to `main`, pull requests targeting `main`, and manual dispatch: the complete Python suite plus CLI smoke test, required Docker integration tests, and frontend tests plus TypeScript and production build. The Docker job checks daemon availability and fails if pytest reports any skipped integration cases. Workflow results are available under the repository's **Actions** tab; the README badge links to this workflow.

Run the legacy CLI smoke example from the project root:

```bash
python -m evaluator run --function greet --tests test_cases/greeting.json
```

Its demo cases are under `test_cases/`. The web application seeds official suites from `backend/test_cases/official/`; these are intentionally separate data sets.

## Schema changes

Before upgrading an existing database, stop the application and back up the
selected database using SQLite's backup API. For the default database, run from
the repository root and choose a new backup filename

```bash
.venv/bin/python - <<'PY'
import sqlite3
from pathlib import Path
source = Path("backend/data/evaluator.sqlite3").resolve()
backup = source.with_name("evaluator-backup.sqlite3")
with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as src:
    with backup.open("xb"):
        pass
    with sqlite3.connect(backup) as dst:
        src.backup(dst)
        assert dst.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not dst.execute("PRAGMA foreign_key_check").fetchall()
PY
```

Adjust the source and backup paths if `DATABASE_URL` selects another database.
Review the backup before running an upgrade. Migration 0006 adds custom tables;
its downgrade removes custom evaluation history.

Alembic config is `backend/alembic.ini`, and current migrations are under `backend/migrations/versions/`. Apply changes with:

```bash
alembic -c backend/alembic.ini upgrade head
```

This command changes the selected database. Use a temporary SQLite URL for migration experiments; back up local data before an intentional upgrade or downgrade. Migration 0005 preserves existing reports on upgrade. Its downgrade maps `running` and `interrupted` to `internal_error`, because the prior schema cannot represent those states; that lifecycle distinction is lost on downgrade.

## API and catalog changes

Routes and response models are in `backend/app/api.py` and `backend/app/schemas.py`. Add exercise metadata and an official suite through the source-controlled catalog and JSON files under `backend/test_cases/official/`, then add or update tests in `backend/tests/`. Startup seeding is the synchronization path. The public API has read routes for official test definitions but no catalog write route.

Do not put evaluation logic in route handlers or pass client-selected function names, cases, image names, or Docker options to the runner. Keep source execution inside the fixed Docker path.

## Execution image maintenance

The backend expects `python-code-evaluator-execution:3.14.7-v2`, declared in `backend/app/execution/limits.py`. The image is built from `backend/execution_image/Dockerfile`; its worker implementation lives in `backend/execution_image/worker.py`. If the image implementation or tag changes, update the runner configuration and build instructions together, then run normal mocked tests and the optional Docker integration tests. Do not relax resource restrictions to make a test pass.

## Troubleshooting

- **Docker unavailable / API returns 503:** start Docker and confirm the fixed image exists locally under the exact configured tag. The app does not fall back to in-process execution.
- **Vite cannot reach API:** start Uvicorn on port 8000. For a non-default backend origin, configure `VITE_API_BASE_URL` and matching `CORS_ORIGINS`.
- **Migration uses an unexpected database:** check `DATABASE_URL` in the current shell before invoking Alembic or Uvicorn. The default file is `backend/data/evaluator.sqlite3`.
- **Lockfile install fails:** use pnpm with the checked-in `frontend/pnpm-lock.yaml`; install dependencies with `pnpm install --frozen-lockfile`.
- **Frontend native package issue on macOS:** verify that Node and installed platform packages match the machine architecture, then use the machine's normal package installation workflow. The repository does not include a machine-specific runtime workaround.
- **Starlette/httpx deprecation notice:** a non-blocking warning was present in the reported baseline. Recheck dependency compatibility when updating the Python requirements.

## Accessibility and release notes

Read [the accessibility notes](../frontend/ACCESSIBILITY.md). They document selected contrast pairs and source-level checks, not full WCAG conformance. Monaco keyboard behavior and assistive-technology support still need manual browser and screen-reader review.

The test counts in the README describe a historical local verification baseline; they are not a guarantee about future changes. The CI badge reflects the most recent hosted workflow for `main` and should be checked for the commit under review.
