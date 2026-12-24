"""End-to-end tests for prepared custom snapshots and SQLite constraints."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.custom_limits import (
    MAX_CUSTOM_SUITE_SNAPSHOT_BYTES,
    MAX_IMPORTED_SUITE_BYTES,
)
from backend.app.database import create_database_engine
from backend.app.models import CustomEvaluation
from backend.app.schemas import CustomEvaluationCreate
from backend.app.services.custom_validation_service import (
    CustomValidationError,
    prepare_custom_evaluation,
    serialize_suite_document,
    validate_suite_document,
)

TARGET_SNAPSHOT_BYTES = 262_144
SOURCE = "def transform(value=0, *, label=None):\n    return value\n"


def _database_json_bytes(value) -> bytes:
    """Use the default JSON encoding used by SQLAlchemy's SQLite JSON type."""
    return json.dumps(value, allow_nan=False).encode("utf-8")


def _cases_at_snapshot_limit() -> list[dict]:
    cases = [
        {
            "name": "Positional and explicit null",
            "args": [2, {"label": "café"}],
            "kwargs": {},
            "expected": None,
        },
        {
            "name": "Keyword and nested Unicode",
            "args": [],
            "kwargs": {"label": {"place": "東京", "flags": [True, False]}},
            "expected": {"ok": True},
        },
    ]
    cases.extend(
        {
            "name": f"Unicode boundary {index:02d}",
            "args": [],
            "kwargs": {},
            "expected": "",
        }
        for index in range(2, 50)
    )

    serialized_size = len(_database_json_bytes(cases))
    remaining = TARGET_SNAPSHOT_BYTES - serialized_size
    for case in cases[2:]:
        current_value_size = len(_database_json_bytes(case["expected"]))
        available = min(8192 - current_value_size, remaining)
        if available <= 0:
            continue
        unicode_count, ascii_count = divmod(available, 6)
        case["expected"] = "é" * unicode_count + "x" * ascii_count
        remaining -= available
        if remaining == 0:
            break

    assert remaining == 0, "case and expected-value limits must allow the target snapshot"
    assert len(_database_json_bytes(cases)) == TARGET_SNAPSHOT_BYTES
    assert all(
        len(_database_json_bytes(case["expected"])) <= 8192 for case in cases
    )
    return cases


def _suite_document(cases: list[dict]) -> dict:
    return {
        "format": "python-code-evaluator.test-suite",
        "version": 1,
        "name": "Unicode database boundary",
        "function_name": "transform",
        "comparison": {"mode": "exact"},
        "test_cases": cases,
    }


def _prepared_from_cases(cases: list[dict]):
    request = CustomEvaluationCreate(
        name="Unicode database boundary",
        original_filename="transform.py",
        source_code=SOURCE,
        function_name="transform",
        comparison={"mode": "exact"},
        test_cases=cases,
    )
    return prepare_custom_evaluation(request)


def _model_from_prepared(prepared, **overrides) -> CustomEvaluation:
    values = {
        "name": prepared.name,
        "original_filename": prepared.original_filename,
        "source_code": prepared.source_code,
        "function_name": prepared.function_name,
        "function_signature": prepared.function_signature,
        "comparison_mode": prepared.comparison_mode,
        "tolerance": prepared.tolerance,
        "test_cases_snapshot": prepared.test_cases_snapshot,
        "planned_test_count": prepared.planned_test_count,
        "status": "running",
        "total_tests": 0,
        "passed_tests": 0,
        "failed_tests": 0,
        "error_tests": 0,
        "success_rate": None,
        "duration_ms": 0,
        "execution_owner": "phase-2c-test-owner",
        "lease_expires_at": datetime.now(timezone.utc) + timedelta(minutes=1),
        "completed_at": None,
    }
    values.update(overrides)
    return CustomEvaluation(**values)


def test_prepared_snapshot_round_trips_through_suite_validation_and_database(
    migrated_database,
):
    cases = [
        {
            "name": "Positional input",
            "args": [3, {"text": "café"}],
            "kwargs": {},
            "expected": {"value": 6, "unicode": "東京"},
        },
        {
            "name": "Keyword input and explicit null",
            "args": [],
            "kwargs": {"label": "résumé"},
            "expected": None,
        },
    ]
    document = _suite_document(cases)
    imported_bytes = json.dumps(
        document, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    validated = validate_suite_document(imported_bytes)
    canonical = serialize_suite_document(validated)
    prepared = _prepared_from_cases(
        [case.model_dump(mode="json") for case in validated.test_cases]
    )
    expected_snapshot = [case.model_dump(mode="json") for case in validated.test_cases]
    assert len(imported_bytes) <= MAX_IMPORTED_SUITE_BYTES
    assert len(canonical) <= MAX_IMPORTED_SUITE_BYTES
    assert prepared.test_cases_snapshot == expected_snapshot

    engine = create_database_engine(migrated_database)
    try:
        with Session(engine) as session:
            row = _model_from_prepared(prepared)
            session.add(row)
            session.commit()
            evaluation_id = row.id
            session.expire_all()

            stored = session.scalar(
                select(CustomEvaluation).where(CustomEvaluation.id == evaluation_id)
            )
            stored_bytes = session.execute(
                text(
                    "SELECT length(CAST(test_cases_snapshot AS BLOB)) "
                    "FROM custom_evaluations WHERE id = :id"
                ),
                {"id": evaluation_id},
            ).scalar_one()

            assert stored.source_code == SOURCE
            assert stored.function_name == "transform"
            assert stored.function_signature == "transform(value=0, *, label=None)"
            assert stored.comparison_mode == "exact"
            assert stored.tolerance is None
            assert stored.test_cases_snapshot == prepared.test_cases_snapshot
            assert stored.test_cases_snapshot[0]["args"] == [3, {"text": "café"}]
            assert stored.test_cases_snapshot[1]["kwargs"] == {"label": "résumé"}
            assert stored.test_cases_snapshot[1]["expected"] is None
            assert stored_bytes == len(_database_json_bytes(prepared.test_cases_snapshot))
    finally:
        engine.dispose()


def test_exact_database_snapshot_boundary_is_accepted_and_oversize_is_rejected(
    migrated_database,
):
    cases = _cases_at_snapshot_limit()
    raw_document = json.dumps(
        _suite_document(cases), ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    validated = validate_suite_document(raw_document)
    canonical_bytes = serialize_suite_document(validated)
    prepared = _prepared_from_cases(
        [case.model_dump(mode="json") for case in validated.test_cases]
    )
    snapshot_bytes = len(_database_json_bytes(prepared.test_cases_snapshot))

    assert TARGET_SNAPSHOT_BYTES == MAX_CUSTOM_SUITE_SNAPSHOT_BYTES
    assert len(raw_document) < MAX_IMPORTED_SUITE_BYTES
    assert len(canonical_bytes) < MAX_IMPORTED_SUITE_BYTES
    assert snapshot_bytes == TARGET_SNAPSHOT_BYTES
    assert any(
        isinstance(case["expected"], str) and "é" in case["expected"]
        for case in prepared.test_cases_snapshot
    )

    oversized_snapshot = deepcopy(prepared.test_cases_snapshot)
    oversized_snapshot[-1]["expected"] += "x"
    assert len(_database_json_bytes(oversized_snapshot)) == TARGET_SNAPSHOT_BYTES + 1
    oversized_request_cases = deepcopy(cases)
    oversized_request_cases[-1]["expected"] += "x"
    with pytest.raises(CustomValidationError, match="256 KiB"):
        _prepared_from_cases(oversized_request_cases)

    engine = create_database_engine(migrated_database)
    try:
        with Session(engine) as session:
            accepted = _model_from_prepared(prepared)
            session.add(accepted)
            session.commit()
            stored_size = session.execute(
                text(
                    "SELECT length(CAST(test_cases_snapshot AS BLOB)) "
                    "FROM custom_evaluations WHERE id = :id"
                ),
                {"id": accepted.id},
            ).scalar_one()
            assert stored_size == TARGET_SNAPSHOT_BYTES

            rejected = _model_from_prepared(
                prepared,
                name="one byte too large",
                test_cases_snapshot=oversized_snapshot,
                status="interrupted",
                execution_owner=None,
                lease_expires_at=None,
                completed_at=datetime.now(timezone.utc),
            )
            session.add(rejected)
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()
    finally:
        engine.dispose()
