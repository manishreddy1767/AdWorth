
from schemas.request import CampaignRequest
from schemas.evidence import EvidenceBundle

from tools.sqlite_reader import SQLiteReader, placeholders
from tools.brief_reader import BriefReader


class EvidenceRetriever:

    def __init__(self):

        self.db = SQLiteReader()
        self.briefs = BriefReader()

    def retrieve_reports(
        self,
        database,
        table,
        delivery_ids,
        cutoff,
    ):

        if not delivery_ids:
            return []

        params = placeholders(delivery_ids)

        return self.db.query(
            database,
            f"""
            SELECT *
            FROM {table}
            WHERE delivery_id IN ({params})
              AND reported_on <= ?
            ORDER BY reported_on
            """,
            tuple(delivery_ids + [cutoff]),
        )

    def retrieve_scopes(self, scope_ids):

        if not scope_ids:
            return []

        scope_ids = sorted(set(scope_ids))

        return self.db.query(
            "case_scopes.sqlite",
            f"""
            SELECT *
            FROM case_scopes
            WHERE scope_id IN (
                {placeholders(scope_ids)}
            )
            ORDER BY scope_id
            """,
            tuple(scope_ids),
        )

    def retrieve_peer_evidence(
        self,
        bundle,
        scope_ids,
        cutoff,
    ):

        peer_ids = [
            ad["ad_id"]
            for ad in bundle.peer_ads
        ]

        if not peer_ids or not scope_ids:
            return

        bundle.peer_deliveries = self.db.query(
            "delivery_report.sqlite",
            f"""
            SELECT *
            FROM delivery_report
            WHERE ad_id IN (
                {placeholders(peer_ids)}
            )
              AND scope_id IN (
                {placeholders(scope_ids)}
            )
              AND delivery_date <= ?
            ORDER BY delivery_date, delivery_id
            """,
            tuple(
                peer_ids + scope_ids + [cutoff]
            ),
        )

        bundle.peer_scopes = self.retrieve_scopes([
            delivery["scope_id"]
            for delivery in bundle.peer_deliveries
        ])

        delivery_ids = [
            delivery["delivery_id"]
            for delivery in bundle.peer_deliveries
        ]

        bundle.peer_outcome_reports = (
            self.retrieve_reports(
                "outcome_reports.sqlite",
                "outcome_reports",
                delivery_ids,
                cutoff,
            )
        )

        bundle.peer_secondary_reports = (
            self.retrieve_reports(
                "secondary_reports.sqlite",
                "secondary_reports",
                delivery_ids,
                cutoff,
            )
        )

    def retrieve_comparison_evidence(
        self,
        bundle,
        cutoff,
    ):

        seed_ids = [
            delivery["delivery_id"]
            for delivery in bundle.deliveries
        ]

        seed_ids.extend(
            delivery["delivery_id"]
            for delivery in bundle.peer_deliveries
        )

        if not seed_ids:
            return

        seed_comparisons = self.retrieve_reports(
            "ab_tests.sqlite",
            "ab_tests",
            seed_ids,
            cutoff,
        )

        comparison_ids = sorted({
            row["comparison_id"]
            for row in seed_comparisons
        })

        if not comparison_ids:
            return

        comparisons = self.db.query(
            "ab_tests.sqlite",
            f"""
            SELECT *
            FROM ab_tests
            WHERE comparison_id IN (
                {placeholders(comparison_ids)}
            )
              AND reported_on <= ?
            ORDER BY comparison_id, arm_id, delivery_id
            """,
            tuple(comparison_ids + [cutoff]),
        )

        linked_ids = sorted({
            row["delivery_id"]
            for row in comparisons
        })

        linked_deliveries = self.db.query(
            "delivery_report.sqlite",
            f"""
            SELECT *
            FROM delivery_report
            WHERE delivery_id IN (
                {placeholders(linked_ids)}
            )
              AND delivery_date <= ?
            ORDER BY delivery_date, delivery_id
            """,
            tuple(linked_ids + [cutoff]),
        )

        allowed_ads = {
            ad["ad_id"]
            for ad in bundle.ads + bundle.peer_ads
        }

        linked_deliveries = [
            delivery
            for delivery in linked_deliveries
            if delivery["ad_id"] in allowed_ads
        ]

        visible_ids = {
            delivery["delivery_id"]
            for delivery in linked_deliveries
        }

        bundle.ab_tests = [
            row
            for row in comparisons
            if row["delivery_id"] in visible_ids
        ]

        bundle.comparison_deliveries = (
            linked_deliveries
        )

        bundle.comparison_scopes = (
            self.retrieve_scopes([
                delivery["scope_id"]
                for delivery in linked_deliveries
            ])
        )

        linked_ad_ids = {
            delivery["ad_id"]
            for delivery in linked_deliveries
        }

        bundle.comparison_ads = [
            ad
            for ad in bundle.ads + bundle.peer_ads
            if ad["ad_id"] in linked_ad_ids
        ]

        delivery_ids = sorted(visible_ids)

        bundle.comparison_outcome_reports = (
            self.retrieve_reports(
                "outcome_reports.sqlite",
                "outcome_reports",
                delivery_ids,
                cutoff,
            )
        )

        bundle.comparison_secondary_reports = (
            self.retrieve_reports(
                "secondary_reports.sqlite",
                "secondary_reports",
                delivery_ids,
                cutoff,
            )
        )

        if set(linked_ids) != visible_ids:

            bundle.warnings.append(
                "Some comparison deliveries were excluded "
                "by campaign or temporal restrictions"
            )

    def retrieve(
        self,
        request: CampaignRequest,
    ) -> EvidenceBundle:

        cutoff = request.as_of.isoformat()

        bundle = EvidenceBundle(
            request=request,
            brief=self.briefs.get(
                request.campaign_id
            ),
        )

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
            tuple(
                scope_ids + ad_ids + [cutoff]
            ),
        )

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
            tuple(
                scope_ids + ad_ids + [cutoff, cutoff]
            ),
        )

        delivery_ids = [
            delivery["delivery_id"]
            for delivery in bundle.deliveries
        ]

        relevant_scope_ids = {
            delivery["scope_id"]
            for delivery in bundle.deliveries
        }

        relevant_scope_ids.update(
            limit["scope_id"]
            for limit in bundle.ad_limits
        )

        bundle.scopes = [
            scope
            for scope in bundle.scopes
            if (
                scope["case_id"] == request.case_id
                or scope["scope_id"] in relevant_scope_ids
            )
        ]

        bundle.outcome_reports = self.retrieve_reports(
            "outcome_reports.sqlite",
            "outcome_reports",
            delivery_ids,
            cutoff,
        )

        bundle.secondary_reports = self.retrieve_reports(
            "secondary_reports.sqlite",
            "secondary_reports",
            delivery_ids,
            cutoff,
        )

        bundle.video_segments = self.retrieve_reports(
            "video_segment_metrics.sqlite",
            "video_segment_metrics",
            delivery_ids,
            cutoff,
        )

        if not delivery_ids:

            bundle.warnings.append(
                "No historical deliveries visible at cutoff"
            )

        self.retrieve_peer_evidence(
            bundle,
            scope_ids,
            cutoff,
        )

        self.retrieve_comparison_evidence(
            bundle,
            cutoff,
        )

        return bundle
