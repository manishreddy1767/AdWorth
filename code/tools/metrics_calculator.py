
from collections import defaultdict
from dataclasses import dataclass, field
from math import isfinite

from schemas.evidence import EvidenceBundle

from tools.financial_resolver import FinancialResolver


@dataclass
class PerformanceMetrics:
    ad_id: str
    scope_id: str

    spend_usd: float = 0.0
    impressions: int = 0
    clicks: int = 0

    confirmed_outcomes: int | None = None
    outcome_status: str = "unavailable"

    cost_per_outcome: float | None = None
    outcomes_per_dollar: float | None = None
    ctr_pct: float | None = None

    secondary_numerator: int | None = None
    secondary_denominator: int | None = None
    secondary_value: float | None = None
    secondary_status: str = "unavailable"
    secondary_meets_limit: bool | None = None

    primary_value: float | None = None
    primary_status: str = "unavailable"
    primary_unit: str = ""

    source_ids: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class MetricsCalculator:

    @staticmethod
    def safe_divide(numerator, denominator):
        if numerator is None or denominator is None:
            return None

        if denominator <= 0:
            return None

        result = numerator / denominator

        return result if isfinite(result) else None

    @staticmethod
    def latest_reports(reports, key_fields, cutoff):
        latest = {}

        for report in reports:
            if report["reported_on"] > cutoff:
                continue

            key = tuple(report[field] for field in key_fields)

            if (
                key not in latest
                or report["reported_on"] > latest[key]["reported_on"]
            ):
                latest[key] = report

        return latest

    @staticmethod
    def check_limit(value, operator, limit):
        if value is None or limit is None:
            return None

        if operator == "<=":
            return value <= limit

        if operator == ">=":
            return value >= limit

        return None

    def calculate(
        self,
        evidence: EvidenceBundle,
        financial_terms: dict | None = None,
    ) -> list[PerformanceMetrics]:

        request = evidence.request
        cutoff = request.as_of.isoformat()

        financial_terms = financial_terms or {}

        financial_resolver = FinancialResolver()

        outcomes = self.latest_reports(
            evidence.outcome_reports,
            ["delivery_id", "event"],
            cutoff,
        )

        secondary = self.latest_reports(
            evidence.secondary_reports,
            ["delivery_id", "metric"],
            cutoff,
        )

        grouped = defaultdict(list)

        for delivery in evidence.deliveries:
            if delivery["delivery_date"] <= cutoff:
                key = (
                    delivery["ad_id"],
                    delivery["scope_id"],
                )

                grouped[key].append(delivery)

        results = []

        for (ad_id, scope_id), deliveries in grouped.items():

            metrics = PerformanceMetrics(
                ad_id=ad_id,
                scope_id=scope_id,
            )

            metrics.spend_usd = sum(
                d["spend_usd"] for d in deliveries
            )

            metrics.impressions = sum(
                d["impressions"] for d in deliveries
            )

            metrics.clicks = sum(
                d["clicks"] for d in deliveries
            )

            ctr = self.safe_divide(
                metrics.clicks,
                metrics.impressions,
            )

            metrics.ctr_pct = (
                ctr * 100 if ctr is not None else None
            )

            outcome_counts = []
            secondary_counts = []

            pending_outcomes = 0
            missing_outcomes = 0

            pending_secondary = 0
            missing_secondary = 0

            for delivery in deliveries:
                delivery_id = delivery["delivery_id"]

                metrics.source_ids.append(delivery_id)

                outcome = outcomes.get(
                    (delivery_id, request.success_event)
                )

                if outcome is None:
                    missing_outcomes += 1

                else:
                    metrics.source_ids.append(
                        outcome["report_id"]
                    )

                    if outcome["count"] is None:
                        pending_outcomes += 1

                    elif outcome["stage"] == "outcome":
                        outcome_counts.append(
                            outcome["count"]
                        )

                    else:
                        missing_outcomes += 1

                report = secondary.get(
                    (delivery_id, request.secondary_metric)
                )

                if report is None:
                    missing_secondary += 1

                else:
                    metrics.source_ids.append(
                        report["report_id"]
                    )

                    if (
                        report["numerator"] is None
                        or report["denominator"] is None
                    ):
                        pending_secondary += 1

                    else:
                        secondary_counts.append(
                            (
                                report["numerator"],
                                report["denominator"],
                            )
                        )

            # Aggregate confirmed qualifying outcomes.
            if outcome_counts:
                metrics.confirmed_outcomes = sum(
                    outcome_counts
                )

                if pending_outcomes or missing_outcomes:
                    metrics.outcome_status = "partial_window"

                else:
                    metrics.outcome_status = "confirmed"

            elif pending_outcomes:
                metrics.outcome_status = "pending"

            else:
                metrics.outcome_status = "unavailable"

            # Avoid mixing complete spend with incomplete outcomes.
            if metrics.outcome_status == "confirmed":

                metrics.cost_per_outcome = self.safe_divide(
                    metrics.spend_usd,
                    metrics.confirmed_outcomes,
                )

                metrics.outcomes_per_dollar = self.safe_divide(
                    metrics.confirmed_outcomes,
                    metrics.spend_usd,
                )

            # Aggregate secondary counts before division.
            if secondary_counts:
                metrics.secondary_numerator = sum(
                    pair[0] for pair in secondary_counts
                )

                metrics.secondary_denominator = sum(
                    pair[1] for pair in secondary_counts
                )

                rate = self.safe_divide(
                    metrics.secondary_numerator,
                    metrics.secondary_denominator,
                )

                if rate is not None:
                    metrics.secondary_value = rate * 100

                    if pending_secondary or missing_secondary:
                        metrics.secondary_status = "partial_window"

                    else:
                        metrics.secondary_status = "confirmed"

            elif pending_secondary:
                metrics.secondary_status = "pending"

            if metrics.secondary_status == "confirmed":
                metrics.secondary_meets_limit = self.check_limit(
                    metrics.secondary_value,
                    request.secondary_operator,
                    request.secondary_limit_pct,
                )

            # Calculate the requested primary objective.
            metrics.primary_status = metrics.outcome_status

            if request.objective == "cost_per_outcome":

                metrics.primary_unit = "USD"
                metrics.primary_value = metrics.cost_per_outcome

                if (
                    metrics.outcome_status == "confirmed"
                    and metrics.cost_per_outcome is None
                ):
                    metrics.primary_status = "unavailable"

            elif request.objective == "max_confirmed_outcomes":

                metrics.primary_unit = "count"
                metrics.primary_value = metrics.confirmed_outcomes

            
            elif request.objective == "net_value":

                metrics.primary_unit = "USD"

                terms = financial_resolver.resolve(
                    request=request,
                    financial_terms=financial_terms,
                    ad_id=ad_id,
                    scope_id=scope_id,
                )

                if metrics.outcome_status == "confirmed":

                    metrics.primary_value = (
                        financial_resolver.net_value(
                            confirmed_outcomes=(
                                metrics.confirmed_outcomes
                            ),
                            spend_usd=metrics.spend_usd,
                            terms=terms,
                        )
                    )

                    if metrics.primary_value is None:

                        metrics.primary_status = (
                            "unavailable"
                        )

                        metrics.warnings.append(
                            "Complete financial terms required"
                        )

                else:

                    metrics.primary_value = None

                    metrics.primary_status = (
                        metrics.outcome_status
                    )

                    metrics.warnings.append(
                        "Confirmed outcomes required"
                    )


            else:
                metrics.primary_status = "unavailable"

                metrics.warnings.append(
                    f"Unsupported objective: {request.objective}"
                )

            metrics.source_ids = list(
                dict.fromkeys(metrics.source_ids)
            )

            results.append(metrics)

        return sorted(
            results,
            key=lambda item: (
                item.scope_id,
                item.ad_id,
            ),
        )
