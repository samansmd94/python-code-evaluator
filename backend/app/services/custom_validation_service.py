"""Bounded, non-executing validation for custom source and test suites."""

from __future__ import annotations

import ast
import json
import math
from typing import Any, NoReturn

from pydantic import ValidationError

from ..custom_limits import (
    MAX_AST_DEPTH,
    MAX_AST_NODES,
    MAX_CUSTOM_CASE_DATA_BYTES,
    MAX_CUSTOM_SUITE_SNAPSHOT_BYTES,
    MAX_CUSTOM_VALUE_BYTES,
    MAX_FUNCTION_PARAMETERS,
    MAX_IMPORTED_SUITE_BYTES,
    MAX_IMPORT_DOCUMENT_DEPTH,
    MAX_INTEGER_DIGITS,
    MAX_JSON_DEPTH,
    MAX_NORMALIZED_SIGNATURE_BYTES,
)
from ..execution.limits import MAX_CASES_PER_RUN, MAX_SOURCE_BYTES
from ..schemas import (
    CustomEvaluationCreate,
    CustomTestCaseCreate,
    CustomTestSuiteDocument,
    DetectedFunction,
    ParameterMetadata,
    PreparedCustomEvaluation,
    SourceDiagnostic,
    SourceInspectionRead,
    UnsupportedTarget,
)


class CustomValidationError(ValueError):
    """Safe user-correctable validation error with a stable public message."""


class CustomSourceTooLargeError(CustomValidationError):
    """Source payload exceeds the configured UTF-8 byte limit."""


class ImportedSuiteTooLargeError(CustomValidationError):
    """Raw imported suite exceeds its own file-size limit."""


def inspect_source(
    source: str, original_filename: str | None = None
) -> SourceInspectionRead:
    """Statically list supported top-level sync functions without executing source."""
    del original_filename  # Metadata is validated by the request schema; never opened.
    try:
        source_bytes = source.encode("utf-8")
    except UnicodeEncodeError as error:
        raise CustomValidationError("Source must be valid UTF-8 text.") from error
    if len(source_bytes) > MAX_SOURCE_BYTES:
        raise CustomSourceTooLargeError("Source exceeds the 32 KiB limit.")
    bom_removed = source.startswith("\ufeff")
    normalized_source = source[1:] if bom_removed else source
    if not normalized_source.strip():
        raise CustomValidationError("Source must not be empty.")

    try:
        tree = ast.parse(normalized_source, filename="<custom-source>", mode="exec")
        _check_ast_complexity(tree)
    except SyntaxError as error:
        return SourceInspectionRead(
            syntax_valid=False,
            bom_removed=bom_removed,
            functions=[],
            unsupported_targets=[],
            diagnostic=SourceDiagnostic(
                code="syntax_error",
                message=_bounded_message(error.msg),
                line=_positive_location(error.lineno),
                column=_positive_location(error.offset),
                end_line=_positive_location(error.end_lineno),
                end_column=_positive_location(error.end_offset),
            ),
        )
    except (_InspectionLimitError, RecursionError) as error:
        message = str(error) if isinstance(error, _InspectionLimitError) else (
            "Source exceeds the static inspection complexity limit."
        )
        return SourceInspectionRead(
            syntax_valid=None,
            bom_removed=bom_removed,
            functions=[],
            unsupported_targets=[],
            diagnostic=SourceDiagnostic(
                code="inspection_limit",
                message=_bounded_message(message),
            ),
        )
    except ValueError:
        return SourceInspectionRead(
            syntax_valid=False,
            bom_removed=bom_removed,
            functions=[],
            unsupported_targets=[],
            diagnostic=SourceDiagnostic(
                code="parser_error",
                message="Source could not be parsed.",
            ),
        )

    definitions = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    counts: dict[str, int] = {}
    for node in definitions:
        counts[node.name] = counts.get(node.name, 0) + 1

    functions: list[DetectedFunction] = []
    unsupported: list[UnsupportedTarget] = []
    for node in definitions:
        if len(node.name) > 100:
            unsupported.append(
                UnsupportedTarget(
                    name=_bounded_identifier(node.name), reason="name_limit"
                )
            )
            continue
        if isinstance(node, ast.AsyncFunctionDef):
            unsupported.append(
                UnsupportedTarget(
                    name=_bounded_identifier(node.name), reason="async_function"
                )
            )
            continue
        if _contains_yield_in_scope(node):
            unsupported.append(
                UnsupportedTarget(
                    name=_bounded_identifier(node.name), reason="generator_function"
                )
            )
            continue
        try:
            signature, parameters = _function_metadata(node)
        except (ValueError, RecursionError):
            unsupported.append(
                UnsupportedTarget(
                    name=_bounded_identifier(node.name), reason="signature_limit"
                )
            )
            continue
        parameter_count = (
            len(node.args.posonlyargs)
            + len(node.args.args)
            + len(node.args.kwonlyargs)
            + bool(node.args.vararg)
            + bool(node.args.kwarg)
        )
        if parameter_count > MAX_FUNCTION_PARAMETERS:
            unsupported.append(
                UnsupportedTarget(
                    name=_bounded_identifier(node.name), reason="parameter_limit"
                )
            )
            continue
        functions.append(
            DetectedFunction(
                name=node.name,
                signature=signature,
                parameters=parameters,
                ambiguous=counts[node.name] > 1,
            )
        )

    # Definitions nested in classes, functions, or control-flow scopes are
    # intentionally excluded as targets, but reported to explain that choice.
    parents = {
        child: parent
        for parent in ast.walk(tree)
        for child in ast.iter_child_nodes(parent)
    }
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node in definitions:
            continue
        ancestor = parents.get(node)
        reason = "conditional_function"
        while ancestor is not None:
            if isinstance(ancestor, ast.ClassDef):
                reason = "class_method"
                break
            if isinstance(ancestor, (ast.FunctionDef, ast.AsyncFunctionDef)):
                reason = "nested_function"
                break
            ancestor = parents.get(ancestor)
        unsupported.append(
            UnsupportedTarget(
                name=_bounded_identifier(node.name),
                reason=reason,
            )
        )

    return SourceInspectionRead(
        syntax_valid=True,
        bom_removed=bom_removed,
        functions=functions,
        unsupported_targets=unsupported,
    )


def prepare_custom_evaluation(
    request: CustomEvaluationCreate,
) -> PreparedCustomEvaluation:
    """Validate API data and create a database-compatible immutable snapshot."""
    source = request.source_code
    inspected = inspect_source(source)
    if not inspected.syntax_valid:
        if inspected.diagnostic and inspected.diagnostic.code == "inspection_limit":
            raise CustomValidationError(
                "Source exceeds the static inspection complexity limit."
            )
        raise CustomValidationError("Source contains a syntax error and cannot be evaluated.")
    selected = [
        item for item in inspected.functions if item.name == request.function_name
    ]
    if not selected:
        raise CustomValidationError(
            "Selected function is not a supported top-level synchronous function."
        )
    if selected[0].ambiguous:
        raise CustomValidationError("Selected function name is ambiguous in the source.")
    validate_case_values(request.test_cases)
    snapshot = [case.model_dump(mode="json") for case in request.test_cases]
    _check_serialized_limits(snapshot)
    return PreparedCustomEvaluation(
        name=request.name,
        original_filename=request.original_filename,
        source_code=source.removeprefix("\ufeff"),
        function_name=request.function_name,
        function_signature=selected[0].signature,
        comparison_mode=request.comparison.mode,
        tolerance=request.comparison.tolerance,
        test_cases_snapshot=snapshot,
        planned_test_count=len(snapshot),
    )


def validate_suite_document(
    raw: bytes,
    *,
    legacy_name: str | None = None,
    legacy_function_name: str | None = None,
) -> CustomTestSuiteDocument:
    """Validate versioned or legacy positional JSON and return canonical schema."""
    if len(raw) > MAX_IMPORTED_SUITE_BYTES:
        raise ImportedSuiteTooLargeError("Test suite file exceeds the 256 KiB limit.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise CustomValidationError("Test suite must be UTF-8 encoded JSON.") from error
    try:
        value = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_nonstandard_constant,
            parse_int=_parse_bounded_integer,
        )
    except (json.JSONDecodeError, CustomValidationError, ValueError, RecursionError) as error:
        if isinstance(error, CustomValidationError):
            raise
        raise CustomValidationError("Test suite contains invalid JSON.") from error
    _validate_json_tree(value, max_depth=MAX_IMPORT_DOCUMENT_DEPTH)

    if isinstance(value, list):
        if legacy_name is None or legacy_function_name is None:
            raise CustomValidationError(
                "Legacy test lists require suite_name and function_name query parameters."
            )
        cases = []
        for index, item in enumerate(value, start=1):
            if not isinstance(item, dict) or set(item) != {"input", "expected"}:
                raise CustomValidationError(
                f"Legacy test case {index} must contain exactly input and expected."
                )
            if not isinstance(item["input"], list):
                raise CustomValidationError(
                    f"Legacy test case {index} input must be an array."
                )
            cases.append(
                {
                    "name": f"Test case {index}",
                    "args": item["input"],
                    "kwargs": {},
                    "expected": item["expected"],
                }
            )
        value = {
            "format": "python-code-evaluator.test-suite",
            "version": 1,
            "name": legacy_name,
            "function_name": legacy_function_name,
            "comparison": {"mode": "exact"},
            "test_cases": cases,
        }
    try:
        document = CustomTestSuiteDocument.model_validate(value)
    except ValidationError as error:
        first = error.errors(include_url=False)[0]
        location = ".".join(str(part) for part in first["loc"])
        if location == "test_cases":
            message = "test_cases must contain between 1 and 50 items"
        else:
            message = first["msg"]
        raise CustomValidationError(
            f"Invalid test suite field {location or '<root>'}: {message}"
        ) from error
    validate_case_values(document.test_cases)
    snapshot = [case.model_dump(mode="json") for case in document.test_cases]
    _check_serialized_limits(snapshot)
    canonical = serialize_suite_document(document)
    if len(canonical) > MAX_IMPORTED_SUITE_BYTES:
        raise CustomValidationError("Canonical test suite exceeds the 256 KiB limit.")
    return document


def serialize_suite_document(document: CustomTestSuiteDocument) -> bytes:
    """Serialize a suite in a stable UTF-8 JSON representation."""
    return json.dumps(
        document.model_dump(mode="json"),
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def validate_case_values(cases: list[CustomTestCaseCreate]) -> None:
    """Validate JSON-compatible values and database snapshot byte budgets."""
    if not 1 <= len(cases) <= MAX_CASES_PER_RUN:
        raise CustomValidationError("A custom suite must contain between 1 and 50 cases.")
    for index, case in enumerate(cases, start=1):
        try:
            _validate_json_tree(case.args, max_depth=MAX_JSON_DEPTH)
            _validate_json_tree(case.kwargs, max_depth=MAX_JSON_DEPTH)
            _validate_json_tree(case.expected, max_depth=MAX_JSON_DEPTH)
            args_size = len(_database_json(case.args))
            kwargs_size = len(_database_json(case.kwargs))
            expected_size = len(_database_json(case.expected))
        except CustomValidationError:
            raise
        except (TypeError, ValueError, RecursionError) as error:
            raise CustomValidationError(
                f"Test case {index} contains a non-JSON value."
            ) from error
        if args_size + kwargs_size > MAX_CUSTOM_CASE_DATA_BYTES:
            raise CustomValidationError(
                f"Test case {index} arguments exceed the 16 KiB limit."
            )
        if expected_size > MAX_CUSTOM_VALUE_BYTES:
            raise CustomValidationError(
                f"Test case {index} expected output exceeds the 8 KiB limit."
            )


def _check_serialized_limits(snapshot: list[dict[str, Any]]) -> None:
    if len(_database_json(snapshot)) > MAX_CUSTOM_SUITE_SNAPSHOT_BYTES:
        raise CustomValidationError("Complete test suite snapshot exceeds the 256 KiB limit.")


def _database_json(value: Any) -> bytes:
    """Match SQLAlchemy SQLite JSON encoding for the Phase 2B size constraint."""
    return json.dumps(value, allow_nan=False).encode("utf-8")


def _validate_json_tree(value: Any, *, max_depth: int) -> None:
    stack: list[tuple[Any, int]] = [(value, 1)]
    while stack:
        current, depth = stack.pop()
        if depth > max_depth:
            raise CustomValidationError(
                f"JSON nesting exceeds the limit of {MAX_JSON_DEPTH}."
            )
        if current is None or isinstance(current, (str, bool)):
            if isinstance(current, str):
                _ensure_utf8(current)
        elif isinstance(current, int):
            if len(str(abs(current))) > MAX_INTEGER_DIGITS:
                raise CustomValidationError("JSON integer exceeds the supported digit limit.")
        elif isinstance(current, float):
            if not math.isfinite(current):
                raise CustomValidationError("JSON numbers must be finite.")
        elif isinstance(current, list):
            stack.extend((item, depth + 1) for item in current)
        elif isinstance(current, dict):
            for key, item in current.items():
                if not isinstance(key, str):
                    raise CustomValidationError("JSON object keys must be strings.")
                _ensure_utf8(key)
                stack.append((item, depth + 1))
        else:
            raise CustomValidationError("Values must use JSON-compatible types.")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise CustomValidationError("Test suite JSON contains a duplicate object key.")
        result[key] = value
    return result


def _reject_nonstandard_constant(value: str) -> NoReturn:
    raise CustomValidationError(f"JSON constant {value} is not permitted.")


def _parse_bounded_integer(value: str) -> int:
    if len(value.lstrip("-")) > MAX_INTEGER_DIGITS:
        raise CustomValidationError("JSON integer exceeds the supported digit limit.")
    return int(value)


def _check_ast_complexity(tree: ast.AST) -> None:
    stack: list[tuple[ast.AST, int]] = [(tree, 1)]
    count = 0
    while stack:
        node, depth = stack.pop()
        count += 1
        if count > MAX_AST_NODES or depth > MAX_AST_DEPTH:
            raise _InspectionLimitError("Source exceeds the static inspection complexity limit.")
        stack.extend((child, depth + 1) for child in ast.iter_child_nodes(node))


class _InspectionLimitError(ValueError):
    pass


def _function_metadata(node: ast.FunctionDef) -> tuple[str, list[ParameterMetadata]]:
    positional = [*node.args.posonlyargs, *node.args.args]
    positional_defaults: list[ast.expr | None] = [
        *([None] * (len(positional) - len(node.args.defaults))),
        *node.args.defaults,
    ]
    parameters: list[ParameterMetadata] = []
    for index, argument in enumerate(positional):
        kind = (
            "positional_only"
            if index < len(node.args.posonlyargs)
            else "positional_or_keyword"
        )
        parameters.append(
            _parameter(argument, kind, positional_defaults[index])
        )
    if node.args.vararg:
        parameters.append(_parameter(node.args.vararg, "var_positional", None))
    for argument, default in zip(node.args.kwonlyargs, node.args.kw_defaults, strict=True):
        parameters.append(_parameter(argument, "keyword_only", default))
    if node.args.kwarg:
        parameters.append(_parameter(node.args.kwarg, "var_keyword", None))

    stub = ast.FunctionDef(
        name=node.name,
        args=node.args,
        body=[ast.Pass()],
        decorator_list=[],
        returns=node.returns,
        type_comment=None,
        type_params=getattr(node, "type_params", []),
    )
    ast.fix_missing_locations(stub)
    first_line = ast.unparse(stub).splitlines()[0]
    signature = first_line.removeprefix("def ").removesuffix(":")
    if len(signature.encode("utf-8")) > MAX_NORMALIZED_SIGNATURE_BYTES:
        raise ValueError("normalized signature is too long")
    return signature, parameters


def _parameter(argument: ast.arg, kind: str, default: ast.expr | None) -> ParameterMetadata:
    annotation = ast.unparse(argument.annotation) if argument.annotation is not None else None
    default_expression = ast.unparse(default) if default is not None else None
    return ParameterMetadata(
        name=argument.arg,
        kind=kind,  # type: ignore[arg-type]
        annotation=annotation,
        default_expression=default_expression,
    )


def _contains_yield_in_scope(function: ast.FunctionDef) -> bool:
    stack = list(function.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        if isinstance(node, (ast.Yield, ast.YieldFrom)):
            return True
        stack.extend(ast.iter_child_nodes(node))
    return False


def _bounded_message(message: str) -> str:
    return message[:400]


def _positive_location(value: int | None) -> int | None:
    return value if value is not None and value >= 1 else None


def _bounded_identifier(value: str) -> str:
    return value if len(value) <= 200 else value[:197] + "..."


def _ensure_utf8(value: str) -> None:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise CustomValidationError("Text values must be valid UTF-8.") from error
