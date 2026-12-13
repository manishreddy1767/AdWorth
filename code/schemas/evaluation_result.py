
from typing import Literal

from pydantic import BaseModel, Field


class EvaluationIssue(BaseModel):
    category: str
    severity: Literal["critical", "major", "minor"]
    description: str
    source_ids: list[str] = Field(default_factory=list)
    suggested_fix: str | None = None


class EvaluationResult(BaseModel):
    case_id: str

    verdict: Literal["pass", "fail", "review"]

    evidence_score: float = Field(ge=0, le=1)
    reasoning_score: float = Field(ge=0, le=1)
    decision_score: float = Field(ge=0, le=1)

    budget_valid: bool
    eligibility_valid: bool
    constraints_valid: bool
    citations_valid: bool

    issues: list[EvaluationIssue] = Field(default_factory=list)

    summary: str

    semantic_evaluated: bool = True

    @property
    def overall_score(self) -> float:
        return round(
            self.evidence_score * 0.35
            + self.reasoning_score * 0.30
            + self.decision_score * 0.35,
            4,
        )

    @property
    def requires_repair(self) -> bool:
        return self.verdict != "pass" or any(
            issue.severity in ("critical", "major")
            for issue in self.issues
        )

