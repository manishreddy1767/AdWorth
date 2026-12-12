
from typing import Any

from pydantic import BaseModel, Field

from schemas.request import CampaignRequest


class EvidenceReference(BaseModel):
    source_id: str
    detail: str


class CampaignBrief(BaseModel):
    campaign_id: str
    filename: str
    content: str


class EvidenceBundle(BaseModel):
    request: CampaignRequest
    brief: CampaignBrief

    ads: list[dict[str, Any]] = Field(default_factory=list)
    peer_ads: list[dict[str, Any]] = Field(default_factory=list)
    scopes: list[dict[str, Any]] = Field(default_factory=list)
    deliveries: list[dict[str, Any]] = Field(default_factory=list)

    outcome_reports: list[dict[str, Any]] = Field(default_factory=list)
    secondary_reports: list[dict[str, Any]] = Field(default_factory=list)
    ad_limits: list[dict[str, Any]] = Field(default_factory=list)
    ab_tests: list[dict[str, Any]] = Field(default_factory=list)
    video_segments: list[dict[str, Any]] = Field(default_factory=list)

    warnings: list[str] = Field(default_factory=list)

    def summary(self) -> dict:
        return {
            "case_id": self.request.case_id,
            "campaign_id": self.request.campaign_id,
            "ads": len(self.ads),
            "peer_ads": len(self.peer_ads),
            "scopes": len(self.scopes),
            "deliveries": len(self.deliveries),
            "outcome_reports": len(self.outcome_reports),
            "secondary_reports": len(self.secondary_reports),
            "ad_limits": len(self.ad_limits),
            "ab_tests": len(self.ab_tests),
            "video_segments": len(self.video_segments),
            "warnings": self.warnings,
        }
