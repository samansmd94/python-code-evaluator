"""HTTP contract tests for validation-only custom evaluator endpoints."""

import json

import pytest

from backend.app.models import CustomEvaluation, CustomTestResult, EvaluationRun, Submission


def test_inspection_endpoint_returns_static_function_details(client):
    response = client.post(
        "/api/custom-evaluations/inspect",
        json={
            "source_code": "def combine(a, *, extra=None):\n    return a\n",
            "original_filename": "calculator.py",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["syntax_valid"] is True
    assert body["functions"][0]["signature"] == "combine(a, *, extra=None)"
    assert body["functions"][0]["parameters"][1]["kind"] == "keyword_only"


def test_inspection_endpoint_reports_syntax_error_without_execution(client):
    response = client.post(
        "/api/custom-evaluations/inspect",
        json={"source_code": "raise RuntimeError('not executed')\ndef f(: pass"},
    )
    assert response.status_code == 200
    assert response.json()["syntax_valid"] is False
    assert response.json()["diagnostic"]["code"] == "syntax_error"


def test_inspection_endpoint_validates_body_and_filename(client):
    invalid_filename = client.post(
        "/api/custom-evaluations/inspect",
        json={"source_code": "def f(): pass", "original_filename": "../private.py"},
    )
    assert invalid_filename.status_code == 422
    assert invalid_filename.json()["detail"]["code"] == "invalid_request"
    extra_field = client.post(
        "/api/custom-evaluations/inspect",
        json={"source_code": "def f(): pass", "execute": True},
    )
    assert extra_field.status_code == 422
    assert extra_field.json()["detail"]["code"] == "invalid_request"
    empty_source = client.post(
        "/api/custom-evaluations/inspect",
        json={"source_code": "\ufeff  \n"},
    )
    assert empty_source.status_code == 422
    assert empty_source.json()["detail"]["code"] == "invalid_request"


def test_versioned_suite_endpoint_returns_validated_canonical_format(client):
    suite = {
        "format": "python-code-evaluator.test-suite",
        "version": 1,
        "name": "My Suite",
        "function_name": "calculate",
        "test_cases": [{"name": "null output", "args": [], "kwargs": {}, "expected": None}],
    }
    response = client.post(
        "/api/custom-evaluations/test-suites/validate",
        content=json.dumps(suite),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 200
    assert response.json()["format"] == "python-code-evaluator.test-suite"
    assert response.json()["test_cases"][0]["expected"] is None


def test_legacy_suite_endpoint_requires_metadata_and_translates_cases(client):
    body = b'[{"input":[2,3],"expected":5}]'
    no_metadata = client.post(
        "/api/custom-evaluations/test-suites/validate",
        content=body,
        headers={"content-type": "application/json"},
    )
    assert no_metadata.status_code == 422
    imported = client.post(
        "/api/custom-evaluations/test-suites/validate?suite_name=Imported&function_name=add",
        content=body,
        headers={"content-type": "application/json"},
    )
    assert imported.status_code == 200
    case = imported.json()["test_cases"][0]
    assert case == {"name": "Test case 1", "args": [2, 3], "kwargs": {}, "expected": 5}


def test_invalid_suite_document_is_rejected(client):
    response = client.post(
        "/api/custom-evaluations/test-suites/validate",
        content=b'{"format":"python-code-evaluator.test-suite","version":2}',
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_test_suite"


def test_validation_endpoints_do_not_persist_or_execute(client):
    response = client.post(
        "/api/custom-evaluations/inspect",
        json={"source_code": "raise RuntimeError('not executed')\ndef f(): return None"},
    )
    assert response.status_code == 200
    with client.app.state.session_factory() as session:
        assert session.query(CustomEvaluation).count() == 0
        assert session.query(CustomTestResult).count() == 0
        assert session.query(Submission).count() == 0
        assert session.query(EvaluationRun).count() == 0


def test_custom_submission_http_endpoint_remains_unavailable(client):
    response = client.post(
        "/api/custom-evaluations",
        json={"source_code": "raise RuntimeError('must not execute')"},
    )
    assert response.status_code == 404
    with client.app.state.session_factory() as session:
        assert session.query(CustomEvaluation).count() == 0
        assert session.query(CustomTestResult).count() == 0
        assert session.query(Submission).count() == 0
        assert session.query(EvaluationRun).count() == 0


@pytest.mark.parametrize(
    ("raw_document", "query"),
    [
        (
            b'{"format":"python-code-evaluator.test-suite",'
            b'"format":"python-code-evaluator.test-suite","version":1,'
            b'"name":"Duplicate","function_name":"f","test_cases":[]}',
            "",
        ),
        (
            b'{"format":"python-code-evaluator.test-suite","version":1,'
            b'"name":"Duplicate","function_name":"f","test_cases":['
            b'{"name":"nested","args":[{"x":1,"x":2}],"kwargs":{},"expected":null}]}',
            "",
        ),
        (
            b'[{"input":[{"x":1,"x":2}],"expected":5}]',
            "?suite_name=Legacy&function_name=f",
        ),
    ],
    ids=["versioned-root", "versioned-nested-arguments", "legacy-nested-arguments"],
)
def test_http_validation_rejects_duplicate_json_keys_without_persisting_or_executing(
    client, monkeypatch, raw_document, query
):
    """Raw duplicate keys must reach the strict JSON decoder at the HTTP boundary."""
    from backend.app.services import custom_validation_service

    original_loader = custom_validation_service._reject_duplicate_keys
    observed_pairs = []

    def observe_duplicate(pairs):
        observed_pairs.extend(pairs)
        return original_loader(pairs)

    monkeypatch.setattr(
        custom_validation_service, "_reject_duplicate_keys", observe_duplicate
    )
    response = client.post(
        f"/api/custom-evaluations/test-suites/validate{query}",
        content=raw_document,
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == {
        "code": "invalid_test_suite",
        "message": "Test suite JSON contains a duplicate object key.",
    }
    assert len(observed_pairs) > 0
    with client.app.state.session_factory() as session:
        assert session.query(CustomEvaluation).count() == 0
        assert session.query(CustomTestResult).count() == 0
        assert session.query(Submission).count() == 0
        assert session.query(EvaluationRun).count() == 0


def test_custom_source_and_suite_errors_use_stable_structured_codes(client):
    too_large_source = client.post(
        "/api/custom-evaluations/inspect",
        json={"source_code": "x" * (32 * 1024 + 1)},
    )
    invalid_source = client.post(
        "/api/custom-evaluations/inspect", json={"source_code": "   "}
    )
    too_large_suite = client.post(
        "/api/custom-evaluations/test-suites/validate",
        content=b" " * (256 * 1024 + 1),
        headers={"content-type": "application/json"},
    )

    assert too_large_source.status_code == 413
    assert too_large_source.json()["detail"]["code"] == "source_too_large"
    assert invalid_source.status_code == 422
    assert invalid_source.json()["detail"]["code"] == "invalid_request"
    assert too_large_suite.status_code == 413
    assert too_large_suite.json()["detail"]["code"] == "test_suite_too_large"
    assert too_large_suite.json()["detail"]["code"] == "test_suite_too_large"


def test_custom_error_contract_is_documented_without_submission_route(client):
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    assert "post" not in paths.get("/api/custom-evaluations", {})
    assert "CustomAPIErrorResponse" in schema["components"]["schemas"]
    assert "413" in paths["/api/custom-evaluations/inspect"]["post"]["responses"]
    assert "422" in paths["/api/custom-evaluations/test-suites/validate"]["post"]["responses"]
