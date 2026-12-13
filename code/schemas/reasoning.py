from datetime import date

from pydantic import BaseModel, Field

from schemas.campaign_plan import CreativeRecommendation
from schemas.evidence import EvidenceReference


class PlacementRestriction(BaseModel):

    ad_id: str | None = None

    scope_id: str

    max_spend_usd: float = Field(
        default=0,
        ge=0,
        allow_inf_nan=False,
    )

    reason: str

    source_ids: list[str] = Field(
        min_length=1
    )


class ExperimentCostItem(BaseModel):

    description: str

    quantity: float = Field(
        ge=0,
        allow_inf_nan=False,
    )

    unit_price_usd: float = Field(
        ge=0,
        allow_inf_nan=False,
    )


class ExperimentProposal(BaseModel):

    arms: list[str] = Field(
        min_length=2
    )

    varied: list[str] = Field(
        min_length=1
    )

    held_fixed: list[str] = Field(
        min_length=1
    )

    decision_rule: str

    cost_items: list[ExperimentCostItem] = Field(
        default_factory=list
    )

    cost_complete: bool = False

    sample_sizes: dict[str, int] | None = None

    start_date: date | None = None

    deadline: date | None = None

    delivery_days: int | None = Field(
        default=None,
        ge=0,
    )

    reporting_days: int | None = Field(
        default=None,
        ge=0,
    )

    source_ids: list[str] = Field(
        min_length=1
    )


class SensitivityScenario(BaseModel):

    ad_id: str

    scope_id: str

    description: str

    numerator_delta: int = 0

    denominator_delta: int = 0

    source_ids: list[str] = Field(
        min_length=1
    )


class ReasoningPatch(BaseModel):

    case_id: str

    restrictions: list[PlacementRestriction] = Field(
        default_factory=list
    )

    creative_recommendations: list[
        CreativeRecommendation
    ] = Field(
        default_factory=list
    )

    proposed_experiments: list[
        ExperimentProposal
    ] = Field(
        default_factory=list
    )

    sensitivity_scenarios: list[
        SensitivityScenario
    ] = Field(
        default_factory=list
    )

    evidence_refs: list[EvidenceReference] = Field(
        default_factory=list
    )

    contextual_reasoning: str = ""