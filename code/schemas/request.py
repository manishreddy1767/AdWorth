
import csv
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field, field_validator, model_validator


class CampaignRequest(BaseModel):
    case_id: str
    campaign_id: str
    question: str
    as_of: date
    decision_deadline: date
    budget_usd: float = Field(ge=0)

    objective: str
    success_event: str

    outcome_value_usd: float | None = None
    incentive_cost_usd: float | None = None

    secondary_metric: str | None = None
    secondary_operator: str | None = None
    secondary_limit_pct: float | None = None

    @field_validator(
        "outcome_value_usd",
        "incentive_cost_usd",
        "secondary_metric",
        "secondary_operator",
        "secondary_limit_pct",
        mode="before",
    )
    @classmethod
    def normalize_empty(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def validate_dates(self):
        if self.decision_deadline < self.as_of:
            raise ValueError("Decision deadline precedes cutoff")
        return self


def load_requests(path: str | Path) -> list[CampaignRequest]:
    with open(path, encoding="utf-8-sig", newline="") as file:
        requests = [
            CampaignRequest.model_validate(row)
            for row in csv.DictReader(file)
        ]

    ids = [request.case_id for request in requests]

    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate case IDs detected")

    return requests
