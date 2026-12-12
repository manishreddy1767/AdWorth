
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

    # Peer benchmark evidence.

    peer_scopes: list[dict[str, Any]] = Field(default_factory=list)
    peer_deliveries: list[dict[str, Any]] = Field(default_factory=list)
    peer_outcome_reports: list[dict[str, Any]] = Field(default_factory=list)
    peer_secondary_reports: list[dict[str, Any]] = Field(default_factory=list)

    # Additional experiment evidence.

    comparison_ads: list[dict[str, Any]] = Field(default_factory=list)
    comparison_scopes: list[dict[str, Any]] = Field(default_factory=list)
    comparison_deliveries: list[dict[str, Any]] = Field(default_factory=list)
    comparison_outcome_reports: list[dict[str, Any]] = Field(default_factory=list)
    comparison_secondary_reports: list[dict[str, Any]] = Field(default_factory=list)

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
            "peer_deliveries": len(self.peer_deliveries),
            "peer_outcome_reports": len(self.peer_outcome_reports),
            "peer_secondary_reports": len(self.peer_secondary_reports),
            "comparison_deliveries": len(self.comparison_deliveries),
            "comparison_outcome_reports": len(self.comparison_outcome_reports),
            "comparison_secondary_reports": len(self.comparison_secondary_reports),
            "warnings": self.warnings,
        }

    @staticmethod
    def merge_records(first, second, key):

        records = {}

        for record in first + second:
            records[record[key]] = record

        return list(records.values())

    def comparison_view(self):

        return self.model_copy(
            update={
                "ads": self.merge_records(
                    self.ads,
                    self.comparison_ads,
                    "ad_id",
                ),
                "scopes": self.merge_records(
                    self.scopes,
                    self.comparison_scopes,
                    "scope_id",
                ),
                "deliveries": self.merge_records(
                    self.deliveries,
                    self.comparison_deliveries,
                    "delivery_id",
                ),
                "outcome_reports": self.merge_records(
                    self.outcome_reports,
                    self.comparison_outcome_reports,
                    "report_id",
                ),
                "secondary_reports": self.merge_records(
                    self.secondary_reports,
                    self.comparison_secondary_reports,
                    "report_id",
                ),
            }
        )

    def source_ids(self):

        identifiers = {
            self.request.case_id,
            self.request.campaign_id,
            self.brief.filename,
        }

        collections = [
            (self.ads, "ad_id"),
            (self.peer_ads, "ad_id"),
            (self.scopes, "scope_id"),
            (self.deliveries, "delivery_id"),
            (self.outcome_reports, "report_id"),
            (self.secondary_reports, "report_id"),
            (self.ad_limits, "limit_id"),
            (self.ab_tests, "comparison_id"),
            (self.video_segments, "segment_report_id"),
            (self.peer_scopes, "scope_id"),
            (self.peer_deliveries, "delivery_id"),
            (self.peer_outcome_reports, "report_id"),
            (self.peer_secondary_reports, "report_id"),
            (self.comparison_ads, "ad_id"),
            (self.comparison_scopes, "scope_id"),
            (self.comparison_deliveries, "delivery_id"),
            (self.comparison_outcome_reports, "report_id"),
            (self.comparison_secondary_reports, "report_id"),
        ]

        for records, key in collections:

            identifiers.update(
                str(record[key])
                for record in records
                if record.get(key) is not None
            )

        return identifiers
