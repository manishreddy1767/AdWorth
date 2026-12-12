
from collections import defaultdict
from dataclasses import dataclass, field

from schemas.evidence import EvidenceBundle
from tools.metrics_calculator import MetricsCalculator


@dataclass
class ArmResult:
    arm_id: str

    ad_ids: list[str] = field(default_factory=list)
    scope_ids: list[str] = field(default_factory=list)
    delivery_ids: list[str] = field(default_factory=list)

    spend_usd: float = 0.0
    confirmed_outcomes: int | None = None
    outcome_status: str = "unavailable"

    cost_per_outcome: float | None = None
    primary_value: float | None = None
    primary_status: str = "unavailable"

    secondary_value: float | None = None
    secondary_status: str = "unavailable"
    secondary_meets_limit: bool | None = None

    source_ids: list[str] = field(default_factory=list)


@dataclass
class ABTestResult:
    comparison_id: str

    assignment_methods: list[str] = field(default_factory=list)
    changed_elements: list[str] = field(default_factory=list)
    held_fixed: list[str] = field(default_factory=list)

    arms: list[ArmResult] = field(default_factory=list)

    preferred_arm: str | None = None
    warnings: list[str] = field(default_factory=list)


class ABTestAnalyzer:

    def __init__(self):
        self.calculator = MetricsCalculator()

    def analyze(
        self,
        evidence: EvidenceBundle,
        financial_terms: dict | None = None,
    ) -> list[ABTestResult]:

        evidence = evidence.comparison_view()

        cutoff = evidence.request.as_of.isoformat()

        comparisons = defaultdict(list)

        for record in evidence.ab_tests:

            if record["reported_on"] <= cutoff:

                comparisons[
                    record["comparison_id"]
                ].append(record)

        results = []

        for comparison_id, records in comparisons.items():

            result = ABTestResult(
                comparison_id=comparison_id,
                assignment_methods=sorted({
                    r["assignment_method"]
                    for r in records
                    if r["assignment_method"]
                }),
                changed_elements=sorted({
                    r["changed_element"]
                    for r in records
                    if r["changed_element"]
                }),
                held_fixed=sorted({
                    r["held_fixed"]
                    for r in records
                    if r["held_fixed"]
                }),
            )

            arms = defaultdict(set)

            for record in records:

                arms[record["arm_id"]].add(
                    record["delivery_id"]
                )

            for arm_id, delivery_ids in arms.items():

                arm = self._calculate_arm(
                    evidence,
                    arm_id,
                    delivery_ids,
                    financial_terms,
                )

                result.arms.append(arm)

            if len(result.arms) < 2:

                result.warnings.append(
                    "Fewer than two visible experiment arms"
                )

            else:

                result.preferred_arm = self._preferred_arm(
                    evidence,
                    result.arms,
                )

            if len(result.changed_elements) > 1:

                result.warnings.append(
                    "Multiple creative changes; avoid attributing "
                    "the result to a single element"
                )

            if not result.held_fixed:

                result.warnings.append(
                    "Controlled variables are not documented"
                )

            results.append(result)

        return sorted(
            results,
            key=lambda item: item.comparison_id,
        )

    def _calculate_arm(
        self,
        evidence,
        arm_id,
        delivery_ids,
        financial_terms,
    ):

        arm = ArmResult(
            arm_id=arm_id,
            delivery_ids=sorted(delivery_ids),
        )

        deliveries = [
            delivery
            for delivery in evidence.deliveries
            if delivery["delivery_id"] in delivery_ids
        ]

        if not deliveries:
            return arm

        arm.ad_ids = sorted({
            delivery["ad_id"]
            for delivery in deliveries
        })

        arm.scope_ids = sorted({
            delivery["scope_id"]
            for delivery in deliveries
        })

        subset = evidence.model_copy(
            update={
                "deliveries": deliveries,
                "outcome_reports": [
                    report
                    for report in evidence.outcome_reports
                    if report["delivery_id"] in delivery_ids
                ],
                "secondary_reports": [
                    report
                    for report in evidence.secondary_reports
                    if report["delivery_id"] in delivery_ids
                ],
            }
        )

        metrics = self.calculator.calculate(
            subset,
            financial_terms,
        )

        arm.spend_usd = sum(
            item.spend_usd for item in metrics
        )

        arm.source_ids = sorted({
            source
            for item in metrics
            for source in item.source_ids
        })

        counts = [
            item.confirmed_outcomes
            for item in metrics
            if item.confirmed_outcomes is not None
        ]

        if counts:
            arm.confirmed_outcomes = sum(counts)

        complete = (
            len(deliveries) == len(delivery_ids)
            and bool(metrics)
        )

        if complete and all(
            item.outcome_status == "confirmed"
            for item in metrics
        ):

            arm.outcome_status = "confirmed"

            arm.cost_per_outcome = (
                self.calculator.safe_divide(
                    arm.spend_usd,
                    arm.confirmed_outcomes,
                )
            )

        elif counts:

            arm.outcome_status = "partial_window"

        elif any(
            item.outcome_status == "pending"
            for item in metrics
        ):

            arm.outcome_status = "pending"

        objective = evidence.request.objective

        arm.primary_status = arm.outcome_status

        if objective == "cost_per_outcome":

            arm.primary_value = arm.cost_per_outcome

        elif objective == "max_confirmed_outcomes":

            arm.primary_value = arm.confirmed_outcomes

        elif objective == "net_value":

            if complete and all(
                item.primary_status == "confirmed"
                and item.primary_value is not None
                for item in metrics
            ):

                arm.primary_value = sum(
                    item.primary_value
                    for item in metrics
                )

            else:
                arm.primary_status = "unavailable"

        if (
            arm.primary_value is None
            and arm.primary_status == "confirmed"
        ):

            arm.primary_status = "unavailable"

        if complete and all(
            item.secondary_status == "confirmed"
            for item in metrics
        ):

            numerator = sum(
                item.secondary_numerator
                for item in metrics
            )

            denominator = sum(
                item.secondary_denominator
                for item in metrics
            )

            rate = self.calculator.safe_divide(
                numerator,
                denominator,
            )

            if rate is not None:

                arm.secondary_value = rate * 100
                arm.secondary_status = "confirmed"

                arm.secondary_meets_limit = (
                    self.calculator.check_limit(
                        arm.secondary_value,
                        evidence.request.secondary_operator,
                        evidence.request.secondary_limit_pct,
                    )
                )

        elif any(
            item.secondary_value is not None
            for item in metrics
        ):

            arm.secondary_status = "partial_window"

        elif any(
            item.secondary_status == "pending"
            for item in metrics
        ):

            arm.secondary_status = "pending"

        return arm

    @staticmethod
    def _preferred_arm(evidence, arms):

        if any(
            arm.primary_status != "confirmed"
            or arm.secondary_status != "confirmed"
            for arm in arms
        ):
            return None

        qualified = [
            arm for arm in arms
            if arm.primary_value is not None
            and arm.secondary_meets_limit is True
        ]

        if not qualified:
            return None

        objective = evidence.request.objective

        if objective == "cost_per_outcome":

            ranked = sorted(
                qualified,
                key=lambda arm: arm.primary_value,
            )

        else:

            # Normalize benefit when arm spending differs.
            qualified = [
                arm for arm in qualified
                if arm.spend_usd > 0
            ]

            if not qualified:
                return None

            ranked = sorted(
                qualified,
                key=lambda arm: (
                    arm.primary_value / arm.spend_usd
                ),
                reverse=True,
            )

        return ranked[0].arm_id
