"""Validation stage の出力モデル。"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class ValidationIssue(BaseModel):
    severity: Severity
    check: str
    """チェック名(例: "orphan_node", "unresolved_reference", "invalid_unit")。"""
    law_id: str | None = None
    node_id: str | None = None
    message: str


class ValidationReport(BaseModel):
    built_at: str
    law_ids: list[str] = Field(default_factory=list)
    node_count: int = 0
    reference_count: int = 0
    unresolved_reference_count: int = 0
    rule_count: int = 0
    issues: list[ValidationIssue] = Field(default_factory=list)

    @property
    def error_count(self) -> int:
        return sum(1 for i in self.issues if i.severity is Severity.ERROR)

    @property
    def unresolved_reference_rate(self) -> float:
        if self.reference_count == 0:
            return 0.0
        return self.unresolved_reference_count / self.reference_count

    @property
    def passed(self) -> bool:
        return self.error_count == 0
