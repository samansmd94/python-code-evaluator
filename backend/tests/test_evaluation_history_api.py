"""Tests for the compact, paginated evaluation history endpoint."""

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import update

from backend.app.execution.protocol import CaseExecution
from backend.app.main import create_app
from backend.app.models import EvaluationRun


class HistoryRunner:
    """Return deterministic successful values for the official exercise cases."""

    def execute(self, source_code, function_name, test_cases):
        expected = {
            "add": [5, 30, 0, -1],
            "greet": ["Hello Saman", "Hello Python"],
            "divide": [2, None, 0, -2],
        }[function_name]
        return [
            CaseExecution(
                case_number=case.case_number,
                status="syntax_error" if source_code == "def add(:" else "returned",
                actual=(
                    None
                    if source_code == "def add(:"
                    else expected[case.case_number - 1]
                ),
                duration_ms=1,
            )
            for case in test_cases
        ]


def _new_client(database_url):
    app = create_app(database_url, execution_runner=HistoryRunner())
    return app, TestClient(app)


def _submit(
    client,
    suite_slug="addition-default-v1",
    source_code="# saved history fixture",
):
    return client.post(
        "/api/submissions",
        json={
            "test_suite_slug": suite_slug,
            "source_code": source_code,
        },
    )


def test_history_is_empty_for_a_new_database(migrated_database):
    _app, client = _new_client(migrated_database)
    with client:
        response = client.get("/api/evaluations")

    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


def test_history_lists_compact_summaries_in_deterministic_newest_order(
    migrated_database,
):
    app, client = _new_client(migrated_database)
    with client:
        first = _submit(client).json()
        second = _submit(client).json()
        invalid = _submit(client, source_code="def add(:").json()

        # Two equal newest timestamps exercise the ID tie-breaker independent of DB clock precision.
        same_time = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
        earlier_time = datetime(2026, 1, 1, 3, 4, 5, tzinfo=timezone.utc)
        with app.state.session_factory() as session:
            session.execute(
                update(EvaluationRun)
                .where(EvaluationRun.id == first["id"])
                .values(created_at=earlier_time)
            )
            session.execute(
                update(EvaluationRun)
                .where(EvaluationRun.id.in_([second["id"], invalid["id"]]))
                .values(created_at=same_time)
            )
            session.commit()

        response = client.get("/api/evaluations")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert [item["id"] for item in body["items"]] == [
        invalid["id"], second["id"], first["id"]
    ]
    summary = body["items"][0]
    assert summary == {
        "id": invalid["id"],
        "exercise_slug": "addition",
        "exercise_title": "Add Two Numbers",
        "test_suite_slug": "addition-default-v1",
        "test_suite_name": "Addition Test Suite",
        "created_at": same_time.replace(tzinfo=None).isoformat(),
        "status": "invalid_submission",
        "passed_tests": 0,
        "failed_tests": 0,
        "total_tests": 4,
        "success_rate": 0.0,
        "duration_ms": summary["duration_ms"],
    }
    assert "source_code" not in summary
    assert "test_results" not in summary
    assert "expected_output" not in summary
    assert "actual_output" not in summary


def test_history_filters_by_exercise_and_paginates(migrated_database):
    _app, client = _new_client(migrated_database)
    with client:
        _submit(client, "addition-default-v1")
        _submit(client, "greeting-default-v1")
        _submit(client, "addition-default-v1")

        filtered = client.get("/api/evaluations?exercise_slug=addition")
        page = client.get("/api/evaluations?limit=2&offset=2")

    assert filtered.status_code == 200
    assert filtered.json()["total"] == 2
    assert {item["exercise_slug"] for item in filtered.json()["items"]} == {"addition"}
    assert page.status_code == 200
    assert page.json()["total"] == 3
    assert page.json()["limit"] == 2
    assert page.json()["offset"] == 2
    assert len(page.json()["items"]) == 1


def test_history_rejects_unknown_exercise_and_invalid_pagination(migrated_database):
    _app, client = _new_client(migrated_database)
    with client:
        assert client.get("/api/evaluations?exercise_slug=unknown").status_code == 404
        assert client.get("/api/evaluations?limit=0").status_code == 422
        assert client.get("/api/evaluations?limit=101").status_code == 422
        assert client.get("/api/evaluations?offset=-1").status_code == 422
        assert client.get("/api/evaluations?exercise_slug=").status_code == 422
        assert client.get("/api/evaluations?limit=100").status_code == 200
