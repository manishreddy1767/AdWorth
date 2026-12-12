
from pydantic import BaseModel, Field


class FinancialTerm(BaseModel):

    ad_id: str | None = None

    scope_id: str | None = None

    outcome_value_usd: float | None = Field(
        default=None,
        ge=0,
    )

    incentive_cost_usd: float | None = Field(
        default=None,
        ge=0,
    )

    value_is_net_of_incentives: bool = False

    source_ids: list[str] = Field(
        default_factory=list
    )

    explanation: str = ""


class RequestInterpretation(BaseModel):

    case_id: str

    objective_description: str

    qualifying_outcome: str

    measurement_requirements: list[str] = Field(
        default_factory=list
    )

    financial_terms: list[FinancialTerm] = Field(
        default_factory=list
    )

    additional_constraints: list[str] = Field(
        default_factory=list
    )

    creative_analysis_required: bool = False

    experiment_analysis_required: bool = False

    experiment_proposal_required: bool = False

    experiment_cost_required: bool = False

    forecast_required: bool = False

    uncertainty_required: bool = False

    peer_analysis_required: bool = False

    unresolved_questions: list[str] = Field(
        default_factory=list
    )

    
    def financial_mapping(self):

        result = {}

        for term in self.financial_terms:

            if term.ad_id is None:

                key = (
                    (None, term.scope_id)
                    if term.scope_id
                    else None
                )

            elif term.scope_id:

                key = (
                    term.ad_id,
                    term.scope_id,
                )

            else:

                key = term.ad_id

            result[key] = {
                "outcome_value_usd":
                    term.outcome_value_usd,

                "incentive_cost_usd":
                    term.incentive_cost_usd,

                "value_is_net_of_incentives":
                    term.value_is_net_of_incentives,
            }

        return result
