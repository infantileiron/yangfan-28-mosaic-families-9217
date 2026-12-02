from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints
from typing import Annotated

from src.constants.workflow import Decision

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
UnitValue = Annotated[float, Field(ge=0.0, le=1.0)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Request):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class Import(Request):
    name: Name
    csv: Annotated[str, StringConstraints(min_length=1, max_length=1_000_000)]


class RunRequest(Request):
    dataset_id: Annotated[str, StringConstraints(min_length=36, max_length=36)]
    label: Name
    parameter: FiniteFloat
    reference_instrument: Code | None = None


class ReviewRequest(Request):
    decision: Decision
    samples: Annotated[list[Annotated[str, StringConstraints(min_length=1, max_length=120)]], Field(max_length=500)]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=1000)]


class InstrumentRequest(Request):
    code: Code
    name: Name
    is_reference: bool = False
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] | None = None


class SwatchRequest(Request):
    code: Code
    name: Name


class CalibrationReading(Request):
    swatch_code: Code
    rotation_match: UnitValue
    mirror_match: UnitValue
    vertical_continuity: UnitValue
    horizontal_continuity: UnitValue
    interior_density: UnitValue


class CalibrationRequest(Request):
    instrument_code: Code
    readings: Annotated[list[CalibrationReading], Field(min_length=1, max_length=100)]


class WithdrawRequest(Request):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=1000)]
