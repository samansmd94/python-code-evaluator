"""Strict models for data crossing the Docker process boundary."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CaseInput(BaseModel):
    """One trusted test case input sent into the container."""

    model_config = ConfigDict(extra="forbid")

    case_number: int = Field(ge=1)
    input_data: list[Any]


class CaseExecution(BaseModel):
    """A bounded execution result returned by the trusted in-container worker."""

    model_config = ConfigDict(extra="forbid")

    case_number: int = Field(ge=1)
    status: Literal[
        "returned",
        "syntax_error",
        "missing_function",
        "runtime_error",
        "timeout",
        "output_limit",
    ]
    actual: Any = None
    duration_ms: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_actual_presence(self) -> "CaseExecution":
        if self.status == "returned" and "actual" not in self.model_fields_set:
            raise ValueError("returned outcomes must include actual, even when null")
        if self.status != "returned" and self.actual is not None:
            raise ValueError("non-returned outcomes cannot include an actual value")
        return self


class WorkerResponse(BaseModel):
    """The complete JSON response from the fixed execution image."""

    model_config = ConfigDict(extra="forbid")

    results: list[CaseExecution]
