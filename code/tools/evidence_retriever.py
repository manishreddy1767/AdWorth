
from schemas.request import CampaignRequest
from schemas.evidence import EvidenceBundle

from tools.sqlite_reader import SQLiteReader, placeholders
from tools.brief_reader import BriefReader


class EvidenceRetriever:
    def __init__(self):
        self.db = SQLiteReader()
        self.briefs = BriefReader()

    def retrieve(
        self,
        request: CampaignRequest,
    ) -> EvidenceBundle:

        cutoff = request.as_of.isoformat()

        bundle = EvidenceBundle(
            request=request,
            brief=self.briefs.get(request.campaign_id),
        )

        # Retrieve campaign and peer advertisements.
        all_ads = self.db.query(
            "ads.sqlite",
            """
            SELECT *
            FROM ads
            WHERE campaign_id = ?
            ORDER BY ad_id
            """,
            (request.campaign_id,),
        )

        bundle.ads = [
            ad for ad in all_ads
            if ad["ad_source"] == "campaign"
        ]

        bundle.peer_ads = [
            ad for ad in all_ads
            if ad["ad_source"] == "peer"
        ]

        # Retrieve decision scopes and historical context.
        bundle.scopes = self.db.query(
            "case_scopes.sqlite",
            """
            SELECT *
            FROM case_scopes
            WHERE case_id = ?
               OR case_id IS NULL
            ORDER BY scope_id
            """,
            (request.case_id,),
        )

        scope_ids = [
            scope["scope_id"]
            for scope in bundle.scopes
        ]

        ad_ids = [
            ad["ad_id"]
            for ad in bundle.ads
        ]

        if not scope_ids or not ad_ids:
            bundle.warnings.append(
                "No relevant scopes or campaign ads found"
            )
            return bundle

        scope_params = placeholders(scope_ids)
        ad_params = placeholders(ad_ids)

        # Retrieve historical deliveries before the cutoff.
        bundle.deliveries = self.db.query(
            "delivery_report.sqlite",
            f"""
            SELECT *
            FROM delivery_report
            WHERE scope_id IN ({scope_params})
              AND ad_id IN ({ad_params})
              AND delivery_date <= ?
            ORDER BY delivery_date, delivery_id
            """,
            tuple(scope_ids + ad_ids + [cutoff]),
        )

        # Retrieve visible spending and capacity limits.
        bundle.ad_limits = self.db.query(
            "ad_limits.sqlite",
            f"""
            SELECT *
            FROM ad_limits
            WHERE scope_id IN ({scope_params})
              AND ad_id IN ({ad_params})
              AND reported_on <= ?
              AND effective_on <= ?
            ORDER BY reported_on, effective_on, limit_id
            """,
            tuple(scope_ids + ad_ids + [cutoff, cutoff]),
        )

        delivery_ids = [
            delivery["delivery_id"]
            for delivery in bundle.deliveries
        ]

        # Remove unrelated historical scopes.
        relevant_scope_ids = {
            delivery["scope_id"]
            for delivery in bundle.deliveries
        }

        bundle.scopes = [
            scope for scope in bundle.scopes
            if scope["case_id"] == request.case_id
            or scope["scope_id"] in relevant_scope_ids
        ]

        if not delivery_ids:
            bundle.warnings.append(
                "No historical deliveries visible at cutoff"
            )
            return bundle

        delivery_params = placeholders(delivery_ids)

        params = tuple(delivery_ids + [cutoff])

        # Retain report history; aggregation will select
        # the appropriate latest visible snapshot.
        bundle.outcome_reports = self.db.query(
            "outcome_reports.sqlite",
            f"""
            SELECT *
            FROM outcome_reports
            WHERE delivery_id IN ({delivery_params})
              AND reported_on <= ?
            ORDER BY reported_on, report_id
            """,
            params,
        )

        bundle.secondary_reports = self.db.query(
            "secondary_reports.sqlite",
            f"""
            SELECT *
            FROM secondary_reports
            WHERE delivery_id IN ({delivery_params})
              AND reported_on <= ?
            ORDER BY reported_on, report_id
            """,
            params,
        )

        bundle.ab_tests = self.db.query(
            "ab_tests.sqlite",
            f"""
            SELECT *
            FROM ab_tests
            WHERE delivery_id IN ({delivery_params})
              AND reported_on <= ?
            ORDER BY comparison_id, arm_id, delivery_id
            """,
            params,
        )

        bundle.video_segments = self.db.query(
            "video_segment_metrics.sqlite",
            f"""
            SELECT *
            FROM video_segment_metrics
            WHERE delivery_id IN ({delivery_params})
              AND reported_on <= ?
            ORDER BY delivery_id, segment_start_ms
            """,
            params,
        )

        return bundle
