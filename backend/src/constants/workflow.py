from enum import Enum


class Role(str, Enum):
    ANALYST = "analyst"
    REVIEWER = "reviewer"
    VIEWER = "viewer"


class Stage(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class Decision(str, Enum):
    APPROVE = "approve"
    HOLD = "hold"


class CalibrationStatus(str, Enum):
    ACTIVE = "active"
    WITHDRAWN = "withdrawn"


class HoldReason(str, Enum):
    DISCONNECTED = "disconnected"
