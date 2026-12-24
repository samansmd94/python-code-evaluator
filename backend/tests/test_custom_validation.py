"""Validation tests for custom source and test-suite preparation."""

import json

import pytest
from pydantic import ValidationError

from backend.app.custom_limits import (
    MAX_IMPORTED_SUITE_BYTES,
    MAX_SOURCE_BYTES,
)
from backend.app.schemas import (
    ComparisonSettings,
    CustomEvaluationCreate,
    CustomTestCaseCreate,
    CustomTestSuiteDocument,
    SourceInspectionRequest,
)
from backend.app.services.custom_validation_service import (
    CustomValidationError,
    inspect_source,
    prepare_custom_evaluation,
    serialize_suite_document,
    validate_suite_document,
)


def test_inspection_finds_top_level_functions_and_parameter_metadata():
    result = inspect_source(
        "def calculate(a: int, /, b=2, *items, label: str = 'x', **options) -> int:\n"
        "    return a\n"
    )

    assert result.syntax_valid
    assert result.functions[0].name == "calculate"
    assert result.functions[0].signature == "calculate(a: int, /, b=2, *items, label: str='x', **options) -> int"
    assert [parameter.kind for parameter in result.functions[0].parameters] == [
        "positional_only",
        "positional_or_keyword",
        "var_positional",
        "keyword_only",
        "var_keyword",
    ]
    assert result.functions[0].parameters[0].default_expression is None
    assert result.functions[0].parameters[1].default_expression == "2"


def test_inspection_never_executes_module_statements_or_defaults():
    result = inspect_source(
        "raise RuntimeError('must not run')\n"
        "def target(value=raise_if_evaluated()):\n"
        "    return value\n"
    )
    # Default expressions and module statements are parsed, never executed.
    assert result.syntax_valid
    assert result.functions[0].name == "target"
    valid = inspect_source(
        "def dangerous(value=print('not run')):\n"
        "    return value\n"
    )
    assert valid.syntax_valid
    assert valid.functions[0].parameters[0].default_expression == "print('not run')"


def test_inspection_does_not_evaluate_decorators_or_annotations():
    result = inspect_source(
        "raise RuntimeError('module statement must not execute')\n"
        "@decorator_that_must_not_run()\n"
        "def target(value: annotation_that_must_not_run() = default_that_must_not_run()):\n"
        "    return value\n"
    )
    assert result.syntax_valid
    assert result.functions[0].name == "target"
    assert result.functions[0].parameters[0].annotation == "annotation_that_must_not_run()"


def test_inspection_reports_syntax_error_and_bom():
    invalid = inspect_source("def broken(:\n    pass")
    assert not invalid.syntax_valid
    assert invalid.diagnostic is not None
    assert invalid.diagnostic.code == "syntax_error"
    assert invalid.diagnostic.line == 1

    valid = inspect_source("\ufeffdef add(a, b):\n    return a + b\n")
    assert valid.bom_removed
    assert valid.functions[0].signature == "add(a, b)"


def test_inspection_preserves_pep695_type_parameters_in_signature():
    result = inspect_source("def identity[T](value: T) -> T:\n    return value\n")
    assert result.syntax_valid
    assert result.functions[0].signature == "identity[T](value: T) -> T"


def test_inspection_marks_unsupported_and_ambiguous_targets():
    result = inspect_source(
        "async def asynchronous():\n    pass\n"
        "def values():\n    yield 1\n"
        "def duplicate():\n    pass\n"
        "def duplicate():\n    pass\n"
        "class Example:\n    def method(self):\n        pass\n"
        "if True:\n    def conditional():\n        pass\n"
    )
    assert [item.name for item in result.functions if item.ambiguous] == [
        "duplicate",
        "duplicate",
    ]
    assert {item.reason for item in result.unsupported_targets} >= {
        "async_function",
        "generator_function",
        "class_method",
        "conditional_function",
    }


def test_nested_helper_generator_does_not_make_outer_a_generator():
    result = inspect_source(
        "def outer():\n"
        "    def helper():\n"
        "        yield 1\n"
        "    return helper\n"
    )
    assert result.functions[0].name == "outer"
    assert any(
        item.name == "helper" and item.reason == "nested_function"
        for item in result.unsupported_targets
    )


def test_inspection_enforces_source_byte_limit_and_filename_policy():
    with pytest.raises(CustomValidationError, match="32 KiB"):
        inspect_source("#" + "x" * MAX_SOURCE_BYTES)
    with pytest.raises(ValidationError):
        SourceInspectionRequest(source_code="def f(): pass", original_filename="../secret.py")
    with pytest.raises(ValidationError):
        SourceInspectionRequest(source_code="def f(): pass", original_filename="source.txt")
    with pytest.raises(CustomValidationError, match="not be empty"):
        inspect_source("\ufeff  \n")
    with pytest.raises(CustomValidationError, match="UTF-8"):
        inspect_source("\ud800")
    at_limit = inspect_source("#" + "x" * (MAX_SOURCE_BYTES - 1))
    assert at_limit.syntax_valid
    multibyte_at_limit = "#" + "é" * 16383 + "x"
    assert len(multibyte_at_limit.encode("utf-8")) == MAX_SOURCE_BYTES
    assert inspect_source(multibyte_at_limit).syntax_valid
    with pytest.raises(CustomValidationError, match="32 KiB"):
        inspect_source("#" + "é" * 16384)
    multibyte_at_limit = "#" + "é" * 16383 + "x"
    assert len(multibyte_at_limit.encode("utf-8")) == MAX_SOURCE_BYTES
    assert inspect_source(multibyte_at_limit).syntax_valid
    with pytest.raises(CustomValidationError, match="32 KiB"):
        inspect_source("#" + "é" * 16384)
    multibyte_at_limit = "#" + "é" * 16383 + "x"
    assert len(multibyte_at_limit.encode("utf-8")) == MAX_SOURCE_BYTES
    assert inspect_source(multibyte_at_limit).syntax_valid
    with pytest.raises(CustomValidationError, match="32 KiB"):
        inspect_source("#" + "é" * 16384)


def test_comparison_settings_require_valid_tolerance():
    assert ComparisonSettings(mode="exact").tolerance is None
    assert ComparisonSettings(mode="tolerance", tolerance=0).tolerance == 0
    for data in (
        {"mode": "exact", "tolerance": 0.1},
        {"mode": "tolerance"},
        {"mode": "tolerance", "tolerance": -0.1},
        {"mode": "tolerance", "tolerance": float("inf")},
        {"mode": "tolerance", "tolerance": True},
        {"mode": "approximate"},
        {"mode": "approximate"},
        {"mode": "approximate"},
    ):
        with pytest.raises(ValidationError):
            ComparisonSettings.model_validate(data)


def test_custom_case_requires_expected_even_when_expected_is_null():
    case = CustomTestCaseCreate(name=" nullable ", expected=None)
    assert case.name == "nullable"
    assert case.expected is None
    with pytest.raises(ValidationError):
        CustomTestCaseCreate.model_validate({"name": "missing"})
    with pytest.raises(ValidationError):
        CustomTestCaseCreate(name="  ", expected=None)


def test_prepare_custom_evaluation_preserves_complete_snapshots():
    request = CustomEvaluationCreate(
        name=" Demo ",
        source_code="\ufeffdef combine(a, *, extra=None):\n    return [a, extra]\n",
        function_name="combine",
        comparison={"mode": "tolerance", "tolerance": 0.0},
        test_cases=[
            {
                "name": "nested",
                "args": [[1, {"ok": True}]],
                "kwargs": {"extra": None},
                "expected": [1, None],
            },
            {"name": "zero args", "args": [], "kwargs": {}, "expected": None},
        ],
    )
    prepared = prepare_custom_evaluation(request)
    assert prepared.name == "Demo"
    assert prepared.source_code.startswith("def combine")
    assert prepared.function_signature == "combine(a, *, extra=None)"
    assert prepared.planned_test_count == 2
    assert prepared.test_cases_snapshot[1]["expected"] is None
    assert prepared.comparison_mode == "tolerance"
    assert prepared.tolerance == 0


def test_prepare_rejects_non_target_ambiguous_and_invalid_source():
    def request(source: str, function_name: str):
        return CustomEvaluationCreate(
            name="Example",
            source_code=source,
            function_name=function_name,
            test_cases=[{"name": "one", "expected": None}],
        )

    with pytest.raises(CustomValidationError, match="top-level"):
        prepare_custom_evaluation(request("class X:\n def f(self): pass", "f"))
    with pytest.raises(CustomValidationError, match="ambiguous"):
        prepare_custom_evaluation(request("def f(): pass\ndef f(): pass", "f"))
    with pytest.raises(CustomValidationError, match="syntax"):
        prepare_custom_evaluation(request("def f(: pass", "f"))


def test_case_validation_rejects_duplicate_names_extra_fields_and_limits():
    base = {"format": "python-code-evaluator.test-suite", "version": 1,
            "name": "Suite", "function_name": "f", "test_cases": [
                {"name": "Same", "expected": None}, {"name": "same", "expected": 1}
            ]}
    with pytest.raises(ValidationError):
        CustomTestSuiteDocument.model_validate(base)
    with pytest.raises(ValidationError):
        CustomTestSuiteDocument.model_validate({**base, "unexpected": True})
    with pytest.raises(ValidationError):
        CustomTestSuiteDocument.model_validate(
            {**base, "test_cases": [{"name": "x", "args": "wrong", "expected": None}]}
        )
    with pytest.raises(ValidationError):
        CustomTestCaseCreate.model_validate(
            {"name": "x", "expected": None, "unknown": "rejected"}
        )
    with pytest.raises(ValidationError):
        CustomTestCaseCreate(name="x" * 101, expected=None)
    with pytest.raises(ValidationError):
        CustomTestCaseCreate(name="missing expected")
    with pytest.raises(ValidationError):
        CustomTestSuiteDocument.model_validate(
            {**base, "test_cases": [{"name": str(i), "expected": None} for i in range(51)]}
        )


def test_versioned_suite_validation_and_canonical_round_trip():
    source = {
        "format": "python-code-evaluator.test-suite",
        "version": 1,
        "name": "Nested suite",
        "function_name": "transform",
        "comparison": {"mode": "exact"},
        "test_cases": [{
            "name": "keyword case",
            "args": [],
            "kwargs": {"payload": {"values": [1, True, None, "text"]}},
            "expected": None,
        }],
    }
    document = validate_suite_document(json.dumps(source).encode())
    encoded = serialize_suite_document(document)
    restored = validate_suite_document(encoded)
    assert restored == document
    assert restored.test_cases[0].expected is None


def test_suite_case_count_accepts_the_maximum_and_defaults_to_exact():
    cases = [{"name": f"case {index}", "expected": index} for index in range(50)]
    document = validate_suite_document(
        json.dumps({
            "format": "python-code-evaluator.test-suite",
            "version": 1,
            "name": "Maximum suite",
            "function_name": "f",
            "test_cases": cases,
        }).encode()
    )
    assert len(document.test_cases) == 50
    assert document.comparison.mode == "exact"
    assert document.comparison.tolerance is None


def test_legacy_suite_list_imports_as_positional_cases():
    document = validate_suite_document(
        b'[{"input":[2,3],"expected":5},{"input":[],"expected":null}]',
        legacy_name="Legacy import",
        legacy_function_name="add",
    )
    assert document.function_name == "add"
    assert document.test_cases[0].args == [2, 3]
    assert document.test_cases[0].kwargs == {}
    assert document.test_cases[1].expected is None
    with pytest.raises(CustomValidationError, match="require suite_name"):
        validate_suite_document(b'[]')


@pytest.mark.parametrize(
    "raw",
    [
        b'{"format":"x","format":"y"}',
        b'{"n":NaN}',
        b'{"n":Infinity}',
        b'{"x":1}',
        b"\xff",
    ],
)
def test_suite_import_rejects_duplicate_nonfinite_unknown_and_bad_utf8(raw):
    with pytest.raises(CustomValidationError):
        validate_suite_document(raw)
    with pytest.raises(CustomValidationError):
        validate_suite_document(b"{")


def test_unsupported_version_is_rejected():
    with pytest.raises(CustomValidationError, match="version"):
        validate_suite_document(
            b'{"format":"python-code-evaluator.test-suite","version":9,'
            b'"name":"x","function_name":"f","test_cases":[]}'
        )


def test_suite_import_rejects_oversize_and_invalid_case_shapes():
    with pytest.raises(CustomValidationError, match="256 KiB"):
        validate_suite_document(b" " * (MAX_IMPORTED_SUITE_BYTES + 1))
    with pytest.raises(CustomValidationError, match="exactly input and expected"):
        validate_suite_document(b'[{"input":[],"expected":null,"extra":1}]', legacy_name="A", legacy_function_name="f")
    with pytest.raises(CustomValidationError, match="between 1 and 50"):
        validate_suite_document(b"[]", legacy_name="A", legacy_function_name="f")


def test_custom_case_data_sizes_depth_and_surrogates_are_bounded():
    with pytest.raises(CustomValidationError, match="16 KiB"):
        validate_suite_document(
            json.dumps({"format": "python-code-evaluator.test-suite", "version": 1,
                        "name": "A", "function_name": "f", "test_cases": [
                            {"name": "large arguments", "args": ["x" * (16 * 1024)], "expected": None}
                        ]}).encode()
        )
    with pytest.raises(CustomValidationError, match="8 KiB"):
        validate_suite_document(
            json.dumps({"format": "python-code-evaluator.test-suite", "version": 1,
                        "name": "A", "function_name": "f", "test_cases": [
                            {"name": "large expected", "expected": "x" * (8 * 1024)}
                        ]}).encode()
        )
    nested = None
    for _ in range(21):
        nested = [nested]
    with pytest.raises(CustomValidationError, match="nesting"):
        validate_suite_document(
            json.dumps({"format": "python-code-evaluator.test-suite", "version": 1,
                        "name": "A", "function_name": "f", "test_cases": [
                            {"name": "too nested", "expected": nested}
                        ]}).encode()
        )
    boundary = None
    for _ in range(19):
        boundary = [boundary]
    accepted = validate_suite_document(
        json.dumps({"format": "python-code-evaluator.test-suite", "version": 1,
                    "name": "A", "function_name": "f", "test_cases": [
                        {"name": "depth boundary", "expected": boundary}
                    ]}).encode()
    )
    assert accepted.test_cases[0].expected is not None
    with pytest.raises(CustomValidationError, match="UTF-8"):
        validate_suite_document(
            b'{"format":"python-code-evaluator.test-suite","version":1,"name":"A",'
            b'"function_name":"f","test_cases":[{"name":"x","expected":"\\ud800"}]}'
        )


def test_custom_evaluation_schema_enforces_source_bytes_and_target_name():
    with pytest.raises(ValidationError):
        CustomEvaluationCreate(
            name="large source",
            source_code="#" + "é" * (MAX_SOURCE_BYTES // 2),
            function_name="f",
            test_cases=[{"name": "one", "expected": None}],
        )
    with pytest.raises(ValidationError):
        CustomEvaluationCreate(
            name="bad function",
            source_code="def f(): pass",
            function_name="not-a-function",
            test_cases=[{"name": "one", "expected": None}],
        )


def test_inspection_marks_parameter_and_ast_complexity_limits():
    parameters = ",".join(f"p{i}" for i in range(101))
    result = inspect_source(f"def many({parameters}):\n    return None\n")
    assert result.syntax_valid
    assert any(item.reason == "parameter_limit" for item in result.unsupported_targets)

    result = inspect_source("\n".join("a = 1" for _ in range(4000)))
    assert result.syntax_valid is None
    assert result.diagnostic is not None
    assert result.diagnostic.code == "inspection_limit"
