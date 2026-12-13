
import json
from typing import Literal

from pydantic import BaseModel, Field

from schemas.evidence import EvidenceReference


MetricStatus = Literal[
    "confirmed",
    "pending",
    "unavailable",
    "partial_window",
    "projected",
]


class Scope(BaseModel):
    scope_id: str


class Allocation(BaseModel):
    ad_variant_id: str
    scope: Scope
    allocation_usd: float = Field(gt=0)


class Metric(BaseModel):
    name: str
    value: float | None = None
    unit: str
    status: MetricStatus


class SecondaryMetric(Metric):
    operator: str | None = None
    limit: float | None = None
    meets_limit: bool | None = None


class DecisionMetric(BaseModel):
    ad_variant_id: str
    scope: Scope
    primary: Metric
    secondary: SecondaryMetric | None = None

    spend_usd: float | None = None
    qualifying_outcomes: int | None = None

    secondary_numerator: int | None = None
    secondary_denominator: int | None = None

    projected_outcomes: Metric | None = None
    projected_net_value: Metric | None = None

    sensitivity: list[dict] = Field(
        default_factory=list
    )

    uncertainty: dict | None = None


class CreativeRecommendation(BaseModel):
    ad_variant_id: str | None = None
    element: str
    reference: str
    proposed_change: str
    reason: str
    source_id: str


class Comparison(BaseModel):
    status: Literal["analyzed", "proposed"]
    comparison_id: str | None = None
    arms: list[str]
    varied: list[str]
    held_fixed: list[str]

    finding: str | None = None
    decision_rule: str | None = None

    estimated_cost_usd: float | None = None
    available_for_test_usd: float | None = None
    fits_budget: bool | None = None
    deadline: str | None = None
    fits_deadline: bool | None = None
    sample_sizes: dict[str, int] | None = None
    timing: str | None = None
    cost_breakdown: list[dict] | None = None


class CampaignPlan(BaseModel):
    case_id: str

    allocations: list[Allocation] = Field(default_factory=list)
    unallocated_budget_usd: float = Field(ge=0)

    decision_metrics: list[DecisionMetric] = Field(default_factory=list)
    creative_recommendations: list[CreativeRecommendation] = Field(
        default_factory=list
    )
    comparisons: list[Comparison] = Field(default_factory=list)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)

    rationale: str

    @property
    def total_allocated(self) -> float:
        return round(
            sum(item.allocation_usd for item in self.allocations),
            2,
        )

    def to_csv_row(self) -> dict:
        data = self.model_dump(mode="json")

        comparisons = []
        for comparison in self.comparisons:
            item = comparison.model_dump(
                mode="json", exclude_none=True
            )
            item["comparison_id"] = comparison.comparison_id
            comparisons.append(item)

        def encode(value):
            return json.dumps(
                value,
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
            )

        return {
            "case_id": self.case_id,
            "allocations_json": encode(data["allocations"]),
            "unallocated_budget_usd": self.unallocated_budget_usd,
            "decision_metrics_json": encode(data["decision_metrics"]),
            "creative_recommendations_json": encode(
                data["creative_recommendations"]
            ),
            "comparisons_json": encode(comparisons),
            "evidence_refs_json": encode(data["evidence_refs"]),
            "rationale": self.rationale,
        }
