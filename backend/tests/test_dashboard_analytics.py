"""Tests for database-backed dashboard analytics."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import update

from backend.app.execution.docker_runner import ContainerTimedOutError, DockerUnavailableError
from backend.app.execution.protocol import CaseExecution
from backend.app.main import create_app
from backend.app.models import EvaluationRun


class AnalyticsRunner:
    """Provide deterministic outcomes without requiring Docker in unit tests."""

    def execute(self, source_code, function_name, test_cases):
        expected = {
            "add": [5, 30, 0, 0],
            "greet": ["Hello Saman", "Hello Python"],
            "divide": [2, None, 0, -2],
        }[function_name]
        if "# TIMEOUT" in source_code:
            raise ContainerTimedOutError()
        if "# UNAVAILABLE" in source_code:
            raise DockerUnavailableError()
        if "# INTERNAL" in source_code:
            raise RuntimeError("private infrastructure detail")
        if "# INVALID" in source_code:
            return [
                CaseExecution(case_number=c.case_number, status="syntax_error", duration_ms=0)
                for c in test_cases
            ]
        results = []
        for case in test_cases:
            status = "returned"
            actual = expected[case.case_number - 1]
            if "# MIXED" in source_code and case.case_number == 1:
                actual = "incorrect"
            elif "# MIXED" in source_code and case.case_number == 2:
                status = "runtime_error"
                actual = None
            results.append(CaseExecution(
                case_number=case.case_number,
                status=status,
                actual=actual,
                duration_ms=1,
            ))
        return results


def _make_client(database_url):
    app = create_app(database_url, execution_runner=AnalyticsRunner())
    return app, TestClient(app)


def _submit(client, suite="addition-default-v1", source="# PASS"):
    return client.post("/api/submissions", json={"test_suite_slug": suite, "source_code": source})


def _dashboard(client, date_range="7d"):
    return client.get(f"/api/analytics/dashboard?range={date_range}")


def test_dashboard_empty_database_has_zero_filled_utc_days(migrated_database):
    _app, client = _make_client(migrated_database)
    with client:
        response = _dashboard(client)
    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"range", "overview", "activity", "exercise_breakdown", "recent_evaluations"}
    assert data["range"]["days"] == 7
    assert data["range"]["timezone"] == "UTC"
    assert len(data["activity"]) == 7
    assert data["overview"] == {
        "total_evaluations": 0,
        "completed_evaluations": 0,
        "evaluations_with_failed_tests": 0,
        "evaluations_with_errors": 0,
        "cases_with_recorded_outcomes": 0,
        "passed_tests": 0,
        "failed_tests": 0,
        "error_tests": 0,
        "overall_test_pass_rate": None,
    }
    assert all(day["evaluations"] == 0 for day in data["activity"])
    assert data["exercise_breakdown"] == []
    assert data["recent_evaluations"] == []


def test_dashboard_uses_known_case_outcomes_and_distinguishes_run_categories(
    migrated_database,
):
    _app, client = _make_client(migrated_database)
    with client:
        _submit(client)
        _submit(client, source="# MIXED")
        _submit(client, source="# INVALID")
        _submit(client, source="# TIMEOUT")
        unavailable = _submit(client, source="# UNAVAILABLE")
        internal = _submit(client, source="# INTERNAL")
        assert unavailable.status_code == 503
        assert internal.status_code == 201
        data = _dashboard(client).json()

    overview = data["overview"]
    assert overview["total_evaluations"] == 6
    assert overview["completed_evaluations"] == 2
    assert overview["evaluations_with_failed_tests"] == 1
    # Mixed and invalid runs have case errors; timeout and infrastructure/internal
    # failures are also error runs. The timeout's synthesized rows are excluded.
    assert overview["evaluations_with_errors"] == 5
    assert overview["cases_with_recorded_outcomes"] == 12
    assert overview["passed_tests"] == 6
    assert overview["failed_tests"] == 1
    assert overview["error_tests"] == 5
    assert overview["overall_test_pass_rate"] == 50.0
    assert data["exercise_breakdown"][0]["evaluations"] == 6
    assert data["exercise_breakdown"][0]["cases_with_recorded_outcomes"] == 12
    assert data["exercise_breakdown"][0]["pass_rate"] == 50.0
    assert data["recent_evaluations"][0]["status"] == "internal_error"
    assert all("source_code" not in row and "test_results" not in row for row in data["recent_evaluations"])
    assert all("expected_output" not in row and "input_data" not in row for row in data["recent_evaluations"])


def test_dashboard_ranges_dates_and_exercise_order_are_deterministic(migrated_database):
    app, client = _make_client(migrated_database)
    with client:
        recent_ids = [
            *[_submit(client, "greeting-default-v1").json()["id"] for _ in range(3)],
            _submit(client).json()["id"],
            _submit(client).json()["id"],
            _submit(client, "greeting-default-v1").json()["id"],
            _submit(client, "division-default-v1").json()["id"],
        ]
        today = datetime.now(timezone.utc).date()
        with app.state.session_factory() as session:
            # Include the inclusive start of each range and exclude one day before it.
            dates = [
                today,
                today,
                today,
                today,
                today - timedelta(days=6),
                today - timedelta(days=7),
                today - timedelta(days=29),
            ]
            for evaluation_id, created_date in zip(recent_ids, dates):
                session.execute(
                    update(EvaluationRun)
                    .where(EvaluationRun.id == evaluation_id)
                    .values(created_at=datetime.combine(created_date, datetime.min.time(), tzinfo=timezone.utc))
                )
            session.commit()
        seven = _dashboard(client, "7d").json()
        thirty = _dashboard(client, "30d").json()
        assert client.get("/api/analytics/dashboard?range=90d").status_code == 422

    assert len(seven["activity"]) == 7
    assert len(thirty["activity"]) == 30
    assert seven["activity"][0]["date"] == (today - timedelta(days=6)).isoformat()
    assert seven["activity"][0]["evaluations"] == 1
    assert seven["activity"][-1]["date"] == today.isoformat()
    assert sum(day["evaluations"] for day in seven["activity"]) == 5
    assert sum(day["evaluations"] for day in thirty["activity"]) == 7
    assert seven["exercise_breakdown"][0]["exercise_slug"] == "greeting"


def test_dashboard_recent_evaluations_are_bounded_and_id_tiebreaks(migrated_database):
    app, client = _make_client(migrated_database)
    with client:
        ids = [_submit(client).json()["id"] for _ in range(10)]
        fixed_time = datetime(2026, 1, 2, tzinfo=timezone.utc)
        with app.state.session_factory() as session:
            session.execute(
                update(EvaluationRun)
                .where(EvaluationRun.id.in_(ids))
                .values(created_at=fixed_time)
            )
            session.commit()
        data = _dashboard(client).json()
    assert len(data["recent_evaluations"]) == 8
    assert [row["id"] for row in data["recent_evaluations"]] == sorted(ids, reverse=True)[:8]


def test_dashboard_pass_rate_is_null_when_only_infrastructure_failures_exist(
    migrated_database,
):
    _app, client = _make_client(migrated_database)
    with client:
        assert _submit(client, "division-default-v1", "# UNAVAILABLE").status_code == 503
        data = _dashboard(client).json()
    assert data["overview"]["cases_with_recorded_outcomes"] == 0
    assert data["overview"]["overall_test_pass_rate"] is None
    exercise = data["exercise_breakdown"][0]
    assert exercise["cases_with_recorded_outcomes"] == 0
    assert exercise["pass_rate"] is None
    assert data["recent_evaluations"][0]["success_rate"] is None


def test_report_history_and_dashboard_use_the_same_recorded_outcome_rate(
    migrated_database,
):
    _app, client = _make_client(migrated_database)
    with client:
        completed = _submit(client).json()
        mixed = _submit(client, source="# MIXED").json()
        timeout = _submit(client, source="# TIMEOUT").json()
        history = client.get("/api/evaluations?limit=10").json()
        dashboard = _dashboard(client).json()
        detailed = {
            report["id"]: report
            for report in (
                client.get(f"/api/evaluations/{completed['id']}").json(),
                client.get(f"/api/evaluations/{mixed['id']}").json(),
                client.get(f"/api/evaluations/{timeout['id']}").json(),
            )
        }

    summaries = {row["id"]: row for row in history["items"]}
    recent = {row["id"]: row for row in dashboard["recent_evaluations"]}
    for evaluation_id in detailed:
        assert detailed[evaluation_id]["success_rate"] == summaries[evaluation_id]["success_rate"]
        assert detailed[evaluation_id]["success_rate"] == recent[evaluation_id]["success_rate"]
    assert detailed[completed["id"]]["success_rate"] == 100.0
    assert detailed[mixed["id"]]["success_rate"] == 50.0
    assert detailed[timeout["id"]]["success_rate"] is None
    assert detailed[timeout["id"]]["total_tests"] == 0
    assert detailed[timeout["id"]]["test_results"] == []
