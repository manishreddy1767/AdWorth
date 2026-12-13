
from dataclasses import dataclass, field

from schemas.evidence import EvidenceBundle
from tools.metrics_calculator import PerformanceMetrics
from planning.request_policy import parse_request_policy


@dataclass
class EligibilityResult:
    ad_id: str
    scope_id: str
    eligible: bool

    max_spend_usd: float = 0.0
    scope_max_spend_usd: float = 0.0
    remaining_capacity: int | None = None

    reasons: list[str] = field(default_factory=list)
    source_ids: list[str] = field(default_factory=list)


class EligibilityEngine:

    def evaluate(
        self,
        evidence: EvidenceBundle,
        metrics: list[PerformanceMetrics],
    ) -> list[EligibilityResult]:

        request = evidence.request
        cutoff = request.as_of.isoformat()
        policy = parse_request_policy(request)

        scopes = {
            scope["scope_id"]: scope
            for scope in evidence.scopes
        }

        campaign_ads = {
            ad["ad_id"]
            for ad in evidence.ads
        }

        limits = {}

        for limit in evidence.ad_limits:

            if (
                limit["reported_on"] > cutoff
                or limit["effective_on"] > cutoff
            ):
                continue

            key = (
                limit["ad_id"],
                limit["scope_id"],
            )

            limits.setdefault(key, []).append(limit)

        results = []

        for metric in metrics:

            result = EligibilityResult(
                ad_id=metric.ad_id,
                scope_id=metric.scope_id,
                eligible=False,
                max_spend_usd=request.budget_usd,
                scope_max_spend_usd=request.budget_usd,
            )

            scope = scopes.get(metric.scope_id)

            if metric.ad_id not in campaign_ads:
                result.reasons.append(
                    "Not a client campaign advertisement"
                )

            if (
                scope is None
                or scope["case_id"] != request.case_id
                or scope["eligible"] != 1
            ):
                result.reasons.append(
                    "Scope is not eligible for this request"
                )

            else:
                result.source_ids.append(
                    scope["scope_id"]
                )

                scope_cap = scope["max_spend_usd"]

                if scope_cap is not None:
                    result.scope_max_spend_usd = scope_cap

                    result.max_spend_usd = min(
                        result.max_spend_usd,
                        scope_cap,
                    )

            if (
                metric.primary_status != "confirmed"
                or metric.primary_value is None
            ):
                result.reasons.append(
                    "Primary metric is not confirmed"
                )

            if request.secondary_metric:

                if metric.secondary_status != "confirmed":
                    result.reasons.append(
                        "Secondary metric is not confirmed"
                    )

                elif metric.secondary_meets_limit is not True:
                    result.reasons.append(
                        "Secondary constraint not satisfied"
                    )

            if (
                metric.outcomes_per_dollar is None
                or metric.outcomes_per_dollar <= 0
            ):
                result.reasons.append(
                    "No supported positive outcome efficiency"
                )

            if (
                request.objective == "net_value"
                and metric.primary_value is not None
                and metric.primary_value <= 0
            ):
                result.reasons.append(
                    "Historical net value is non-positive"
                )

            key = (metric.ad_id, metric.scope_id)

            applicable = limits.get(key, [])

            # Select the latest visible effective record
            # independently for each constraint type.
            for field_name in [
                "max_spend_usd",
                "remaining_capacity",
            ]:

                records = [
                    item for item in applicable
                    if item[field_name] is not None
                ]

                if not records:
                    continue

                latest_date = max(
                    (
                        item["effective_on"],
                        item["reported_on"],
                    )
                    for item in records
                )

                latest_records = [
                    item for item in records
                    if (
                        item["effective_on"],
                        item["reported_on"],
                    ) == latest_date
                ]

                selected_value = min(
                    item[field_name]
                    for item in latest_records
                )

                result.source_ids.extend(
                    item["limit_id"]
                    for item in latest_records
                )

                if field_name == "max_spend_usd":

                    result.max_spend_usd = min(
                        result.max_spend_usd,
                        selected_value,
                    )

                else:
                    result.remaining_capacity = selected_value

                    if selected_value == 0:
                        result.max_spend_usd = 0

                    elif (
                        metric.cost_per_outcome is not None
                        and metric.cost_per_outcome > 0
                    ):
                        capacity_cap = (
                            selected_value
                            * metric.cost_per_outcome
                        )

                        result.max_spend_usd = min(
                            result.max_spend_usd,
                            capacity_cap,
                        )

                    else:
                        result.reasons.append(
                            "Cannot estimate capacity-constrained spend"
                        )

            if result.max_spend_usd <= 0:
                result.reasons.append(
                    "No remaining spending capacity"
                )

            if policy.minimum_confirmed_outcomes:
                if (
                    metric.outcome_status != "confirmed"
                    or metric.confirmed_outcomes is None
                    or metric.confirmed_outcomes < policy.minimum_confirmed_outcomes
                ):
                    result.reasons.append(
                        f"Below minimum {policy.minimum_confirmed_outcomes} confirmed outcomes"
                    )
                    result.source_ids.append(request.case_id)

            result.eligible = not result.reasons

            if not result.eligible:
                result.max_spend_usd = 0.0

            result.source_ids = list(
                dict.fromkeys(result.source_ids)
            )

            results.append(result)

        return results
