from collections import Counter, defaultdict
from dataclasses import dataclass
from math import isclose

from schemas.evidence import (
    EvidenceBundle,
    EvidenceReference,
)

from schemas.interpretation import RequestInterpretation
from planning.request_policy import (
    allocation_violations,
    parse_request_policy,
    resolve_financial_interpretation,
)

from schemas.campaign_plan import (
    CampaignPlan,
    Comparison,
    DecisionMetric,
    Metric,
    Scope,
    SecondaryMetric,
)

from tools.metrics_calculator import (
    MetricsCalculator,
    PerformanceMetrics,
)

from tools.ab_test_analyzer import (
    ABTestAnalyzer,
    ABTestResult,
)

from planning.eligibility import (
    EligibilityEngine,
    EligibilityResult,
)

from planning.budget_optimizer import (
    BudgetOptimizer,
    OptimizationResult,
)


@dataclass
class PlanningContext:

    metrics: list[PerformanceMetrics]
    eligibility: list[EligibilityResult]
    optimization: OptimizationResult
    ab_tests: list[ABTestResult]
    plan: CampaignPlan


class PlanBuilder:

    def __init__(self):

        self.calculator = MetricsCalculator()
        self.eligibility_engine = EligibilityEngine()
        self.optimizer = BudgetOptimizer()
        self.ab_analyzer = ABTestAnalyzer()

    @staticmethod
    def validate_financial_sources(
        evidence,
        interpretation,
    ):

        if evidence.request.objective != "net_value":
            return

        valid_sources = evidence.source_ids()

        for term in interpretation.financial_terms:

            if not term.source_ids:

                raise ValueError(
                    "Financial term has no evidence source"
                )

            unknown = (
                set(term.source_ids) - valid_sources
            )

            if unknown:

                raise ValueError(
                    f"Unknown financial sources: {sorted(unknown)}"
                )

    @staticmethod
    def validate_allocations(
        request,
        optimization,
        eligibility,
    ):

        eligibility_map = {
            (item.ad_id, item.scope_id): item
            for item in eligibility
        }

        seen = set()

        scope_totals = defaultdict(float)
        scope_caps = {}

        total = 0.0

        for allocation in optimization.allocations:

            key = (
                allocation.ad_variant_id,
                allocation.scope.scope_id,
            )

            if key in seen:

                raise ValueError(
                    f"Duplicate allocation: {key}"
                )

            seen.add(key)

            candidate = eligibility_map.get(key)

            if candidate is None or not candidate.eligible:

                raise ValueError(
                    f"Ineligible allocation: {key}"
                )

            amount = allocation.allocation_usd

            if amount > candidate.max_spend_usd + 0.000001:

                raise ValueError(
                    f"Ad spending cap exceeded: {key}"
                )

            scope_id = allocation.scope.scope_id

            scope_totals[scope_id] += amount

            scope_caps[scope_id] = min(
                scope_caps.get(
                    scope_id,
                    candidate.scope_max_spend_usd,
                ),
                candidate.scope_max_spend_usd,
            )

            total += amount

        for scope_id, amount in scope_totals.items():

            if amount > scope_caps[scope_id] + 0.000001:

                raise ValueError(
                    f"Scope spending cap exceeded: {scope_id}"
                )

        if total > request.budget_usd + 0.000001:

            raise ValueError(
                "Total campaign budget exceeded"
            )

        if not isclose(
            total + optimization.unallocated_budget_usd,
            request.budget_usd,
            abs_tol=0.000001,
            rel_tol=0,
        ):

            raise ValueError(
                "Campaign budget reconciliation failed"
            )

    @staticmethod
    def build_decision_metrics(
        request,
        metrics,
        optimization,
        interpretation,
    ):

        allocation_map = {
            (
                item.ad_variant_id,
                item.scope.scope_id,
            ): item.allocation_usd

            for item in optimization.allocations
        }

        results = []

        for metric in metrics:

            secondary = None

            if request.secondary_metric:

                secondary = SecondaryMetric(
                    name=request.secondary_metric,
                    value=metric.secondary_value,
                    unit="percent",
                    status=metric.secondary_status,
                    operator=request.secondary_operator,
                    limit=request.secondary_limit_pct,
                    meets_limit=(
                        metric.secondary_meets_limit
                        if metric.secondary_status == "confirmed"
                        else None
                    ),
                )

            decision = DecisionMetric(
                ad_variant_id=metric.ad_id,

                scope=Scope(
                    scope_id=metric.scope_id
                ),

                primary=Metric(
                    name=request.objective,
                    value=metric.primary_value,
                    unit=metric.primary_unit,
                    status=metric.primary_status,
                ),

                secondary=secondary,

                spend_usd=metric.spend_usd,

                qualifying_outcomes=(
                    metric.confirmed_outcomes
                ),

                secondary_numerator=(
                    metric.secondary_numerator
                ),

                secondary_denominator=(
                    metric.secondary_denominator
                ),
            )

            allocation = allocation_map.get(
                (
                    metric.ad_id,
                    metric.scope_id,
                ),
                0,
            )

            if (
                interpretation.forecast_required
                and allocation > 0
                and metric.outcomes_per_dollar is not None
                and metric.outcome_status == "confirmed"
            ):

                decision.projected_outcomes = Metric(
                    name="projected_qualifying_outcomes",
                    value=round(
                        allocation * metric.outcomes_per_dollar,
                        4,
                    ),
                    unit="count",
                    status="projected",
                )

                if (
                    request.objective == "net_value"
                    and metric.primary_value is not None
                    and metric.spend_usd > 0
                ):

                    decision.projected_net_value = Metric(
                        name="projected_net_value",
                        value=round(
                            allocation
                            * metric.primary_value
                            / metric.spend_usd,
                            2,
                        ),
                        unit="USD",
                        status="projected",
                    )

            for reservation in optimization.reservation_forecasts:
                if (
                    reservation["ad_id"] == metric.ad_id
                    and reservation["scope_id"] == metric.scope_id
                ):
                    decision.projected_outcomes = Metric(
                        name="projected_qualifying_outcomes",
                        value=reservation["outcomes"],
                        unit="count",
                        status="projected",
                    )
                    decision.projected_net_value = Metric(
                        name="projected_net_value",
                        value=reservation["net_value"],
                        unit="USD",
                        status="projected",
                    )
            results.append(decision)

        return results

    @staticmethod
    def describe_value(value, status):

        if value is None:
            return status

        return f"{value:.4f} ({status})"

    def build_comparisons(
        self,
        request,
        ab_tests,
    ):

        comparisons = []

        for test in ab_tests:

            findings = []

            if test.assignment_methods:

                findings.append(
                    "Assignment: "
                    + ", ".join(test.assignment_methods)
                )

            for arm in test.arms:

                primary = self.describe_value(
                    arm.primary_value,
                    arm.primary_status,
                )

                secondary = self.describe_value(
                    arm.secondary_value,
                    arm.secondary_status,
                )

                if arm.secondary_meets_limit is True:
                    limit_result = "passes the limit"

                elif arm.secondary_meets_limit is False:
                    limit_result = "fails the limit"

                else:
                    limit_result = "limit not established"

                outcomes = (
                    arm.confirmed_outcomes
                    if arm.confirmed_outcomes is not None
                    else "unavailable"
                )

                findings.append(
                    f"{arm.arm_id}: "
                    f"deliveries={', '.join(arm.delivery_ids)}; "
                    f"spend=${arm.spend_usd:.2f}; "
                    f"qualifying outcomes={outcomes} "
                    f"({arm.outcome_status}); "
                    f"{request.objective}={primary}; "
                    f"{request.secondary_metric}="
                    f"{secondary}% "
                    f"({limit_result})"
                )

            if test.preferred_arm:

                findings.append(
                    f"Observed preferred arm: "
                    f"{test.preferred_arm}. "
                    "This is not proof of statistical significance."
                )

            else:

                findings.append(
                    "No supported preferred arm can be established."
                )

            if test.warnings:

                findings.extend(test.warnings)

            comparisons.append(
                Comparison(
                    status="analyzed",

                    comparison_id=test.comparison_id,

                    arms=[
                        arm.arm_id
                        for arm in test.arms
                    ],

                    varied=test.changed_elements,

                    held_fixed=test.held_fixed,

                    finding=". ".join(findings),
                )
            )

        return comparisons

    @staticmethod
    def build_source_index(evidence):

        request = evidence.request

        cutoff = request.as_of.isoformat()

        sources = {
            request.case_id: (
                f"Client request: objective={request.objective}; "
                f"qualifying event={request.success_event}; "
                f"budget=${request.budget_usd:.2f}; "
                f"secondary limit="
                f"{request.secondary_metric} "
                f"{request.secondary_operator} "
                f"{request.secondary_limit_pct}%; "
                f"cutoff={cutoff}"
            ),

            evidence.brief.filename: (
                "Campaign brief containing the campaign "
                "goal, audience and requirements"
            ),

            request.campaign_id: (
                "Campaign identifier for the client request"
            ),
        }

        view = evidence.comparison_view()

        for ad in view.ads + evidence.peer_ads:

            sources[ad["ad_id"]] = (
                f"Advertisement: "
                f"copy={ad.get('ad_copy')}; "
                f"CTA={ad.get('cta')}; "
                f"media={ad.get('media_path')}"
            )

        for scope in view.scopes + evidence.peer_scopes:

            sources[scope["scope_id"]] = (
                f"Placement: "
                f"country={scope.get('country')}; "
                f"region={scope.get('region')}; "
                f"audience={scope.get('audience')}; "
                f"language={scope.get('language')}; "
                f"platform={scope.get('platform')}; "
                f"channel={scope.get('channel')}; "
                f"eligible={scope.get('eligible')}; "
                f"spend cap={scope.get('max_spend_usd')}"
            )

        for delivery in (
            view.deliveries
            + evidence.peer_deliveries
        ):

            if delivery["delivery_date"] > cutoff:
                continue

            sources[delivery["delivery_id"]] = (
                f"Delivery for {delivery['ad_id']} "
                f"in {delivery['scope_id']} "
                f"on {delivery['delivery_date']}; "
                f"spend=${delivery['spend_usd']}; "
                f"impressions={delivery['impressions']}; "
                f"clicks={delivery['clicks']}"
            )

        for report in (
            view.outcome_reports
            + evidence.peer_outcome_reports
        ):

            if report["reported_on"] > cutoff:
                continue

            sources[report["report_id"]] = (
                f"Outcome report for {report['delivery_id']}; "
                f"event={report['event']}; "
                f"stage={report['stage']}; "
                f"count={report.get('count')}; "
                f"reported={report['reported_on']}; "
                f"settles={report.get('settles_on')}"
            )

        for report in (
            view.secondary_reports
            + evidence.peer_secondary_reports
        ):

            if report["reported_on"] > cutoff:
                continue

            sources[report["report_id"]] = (
                f"Secondary report for {report['delivery_id']}; "
                f"metric={report['metric']}; "
                f"numerator={report.get('numerator')}; "
                f"denominator={report.get('denominator')}; "
                f"window days={report.get('window_days')}; "
                f"reported={report['reported_on']}; "
                f"settles={report.get('settles_on')}"
            )

        for limit in evidence.ad_limits:

            if (
                limit["reported_on"] > cutoff
                or limit["effective_on"] > cutoff
            ):
                continue

            sources[limit["limit_id"]] = (
                f"Limit for {limit['ad_id']} in "
                f"{limit['scope_id']}; "
                f"max spend={limit.get('max_spend_usd')}; "
                f"remaining capacity="
                f"{limit.get('remaining_capacity')}; "
                f"reason={limit.get('reason')}"
            )

        comparison_records = defaultdict(list)

        for record in evidence.ab_tests:

            if record["reported_on"] > cutoff:
                continue

            comparison_records[
                record["comparison_id"]
            ].append(
                f"{record['arm_id']}:{record['delivery_id']}"
            )

        for comparison_id, arms in comparison_records.items():

            sources[comparison_id] = (
                "Recorded comparison assignments: "
                + ", ".join(arms)
            )

        for segment in evidence.video_segments:

            if segment["reported_on"] > cutoff:
                continue

            sources[segment["segment_report_id"]] = (
                f"Video engagement for "
                f"{segment['delivery_id']}; "
                f"window={segment['segment_start_ms']}-"
                f"{segment['segment_end_ms']} ms; "
                f"start playbacks="
                f"{segment.get('playbacks_at_start')}; "
                f"end playbacks="
                f"{segment.get('playbacks_at_end')}; "
                f"CTA clicks={segment.get('cta_clicks')}"
            )

        return sources

    def build_evidence_refs(
        self,
        evidence,
        interpretation,
        metrics,
        eligibility,
        ab_tests,
    ):

        sources = self.build_source_index(evidence)

        identifiers = [
            evidence.request.case_id,
            evidence.brief.filename,
        ]

        for metric in metrics:

            identifiers.extend([
                metric.ad_id,
                metric.scope_id,
            ])

            identifiers.extend(metric.source_ids)

        for candidate in eligibility:

            identifiers.extend(candidate.source_ids)

        for test in ab_tests:

            identifiers.append(test.comparison_id)

            for arm in test.arms:

                identifiers.extend(arm.source_ids)

        if evidence.request.objective == "net_value":

            for term in interpretation.financial_terms:

                identifiers.extend(term.source_ids)

                for source_id in term.source_ids:

                    if source_id in sources:

                        sources[source_id] += (
                            f"; extracted financial term: "
                            f"value={term.outcome_value_usd}, "
                            f"incentive={term.incentive_cost_usd}, "
                            f"net={term.value_is_net_of_incentives}, "
                            f"ad={term.ad_id}, "
                            f"scope={term.scope_id}"
                        )

        references = []

        for source_id in dict.fromkeys(identifiers):

            if source_id not in sources:

                raise ValueError(
                    f"Missing or unavailable evidence source: "
                    f"{source_id}"
                )

            references.append(
                EvidenceReference(
                    source_id=source_id,
                    detail=sources[source_id],
                )
            )

        return references

    @staticmethod
    def build_rationale(
        request,
        metrics,
        eligibility,
        optimization,
        interpretation,
    ):

        metric_map = {
            (metric.ad_id, metric.scope_id): metric
            for metric in metrics
        }

        parts = []

        if optimization.allocations:

            parts.append(
                f"Recommend ${request.budget_usd - optimization.unallocated_budget_usd:.2f} "
                f"of the ${request.budget_usd:.2f} budget "
                f"across {len(optimization.allocations)} "
                f"supported placements."
            )

            for allocation in optimization.allocations:

                metric = metric_map[
                    (
                        allocation.ad_variant_id,
                        allocation.scope.scope_id,
                    )
                ]

                text = (
                    f"Fund {allocation.ad_variant_id} "
                    f"in {allocation.scope.scope_id} "
                    f"with ${allocation.allocation_usd:.2f}: "
                    f"historical {request.objective}="
                    f"{metric.primary_value:.4f} "
                    f"{metric.primary_unit}"
                )

                if metric.secondary_value is not None:

                    text += (
                        f", with {request.secondary_metric}="
                        f"{metric.secondary_value:.4f}% "
                        f"against the "
                        f"{request.secondary_operator} "
                        f"{request.secondary_limit_pct}% limit"
                    )

                parts.append(text + ".")

        else:

            parts.append(
                "No placement currently has sufficient "
                "evidence and eligibility for supported funding."
            )

        rejected = Counter(
            reason
            for candidate in eligibility
            if not candidate.eligible
            for reason in candidate.reasons
        )

        if rejected:

            parts.append(
                "Excluded placements: "
                + "; ".join(
                    f"{reason} ({count})"
                    for reason, count in rejected.items()
                )
                + "."
            )

        parts.append(
            f"Leave ${optimization.unallocated_budget_usd:.2f} "
            "unallocated after rollout."
        )

        if optimization.unallocated_budget_usd > 0:

            parts.append(
                "Reconsider additional funding when "
                "qualifying outcomes and secondary metrics "
                "are confirmed and eligible spending "
                "capacity is available."
            )

        if interpretation.forecast_required:

            parts.append(
                "Forecasts assume historical outcome efficiency "
                "continues under the recommended spending; "
                "they are projections, not confirmed results."
            )

        if interpretation.unresolved_questions:

            parts.append(
                "Unresolved requirements: "
                + "; ".join(
                    interpretation.unresolved_questions
                )
                + "."
            )

        return " ".join(parts)

    def prepare(
        self,
        evidence: EvidenceBundle,
        interpretation: RequestInterpretation,
        restrictions=(),
    ) -> PlanningContext:

        request = evidence.request

        if request.case_id != interpretation.case_id:

            raise ValueError(
                "Request interpretation case ID mismatch"
            )

        interpretation = resolve_financial_interpretation(
            evidence, interpretation
        )
        self.validate_financial_sources(
            evidence,
            interpretation,
        )

        financial_terms = (
            interpretation.financial_mapping()
        )

        metrics = self.calculator.calculate(
            evidence,
            financial_terms,
        )

        eligibility = self.eligibility_engine.evaluate(
            evidence,
            metrics,
        )

        for restriction in restrictions:

            matched = False

            for candidate in eligibility:

                if candidate.scope_id != restriction.scope_id:
                    continue

                if (
                    restriction.ad_id is not None
                    and candidate.ad_id != restriction.ad_id
                ):
                    continue

                matched = True

                candidate.max_spend_usd = min(
                    candidate.max_spend_usd,
                    restriction.max_spend_usd,
                )

                if restriction.ad_id is None:

                    candidate.scope_max_spend_usd = min(
                        candidate.scope_max_spend_usd,
                        restriction.max_spend_usd,
                    )

                candidate.source_ids = list(
                    dict.fromkeys(
                        candidate.source_ids
                        + restriction.source_ids
                    )
                )

                if candidate.max_spend_usd <= 0:

                    candidate.eligible = False

                    candidate.reasons.append(
                        restriction.reason
                    )

            if not matched:

                raise ValueError(
                    "Restriction does not match a placement"
                )


        optimization = self.optimizer.optimize(
            request,
            metrics,
            eligibility,
            financial_terms=financial_terms,
        )
        violations = allocation_violations(request, optimization.allocations)
        if violations:
            raise ValueError("; ".join(violations))

        self.validate_allocations(
            request,
            optimization,
            eligibility,
        )

        ab_tests = self.ab_analyzer.analyze(
            evidence,
            financial_terms,
        )

        plan = CampaignPlan(
            case_id=request.case_id,

            allocations=optimization.allocations,

            unallocated_budget_usd=(
                optimization.unallocated_budget_usd
            ),

            decision_metrics=self.build_decision_metrics(
                request,
                metrics,
                optimization,
                interpretation,
            ),

            creative_recommendations=[],

            comparisons=self.build_comparisons(
                request,
                ab_tests,
            ),

            evidence_refs=self.build_evidence_refs(
                evidence,
                interpretation,
                metrics,
                eligibility,
                ab_tests,
            ),

            rationale=self.build_rationale(
                request,
                metrics,
                eligibility,
                optimization,
                interpretation,
            ),
        )

        policy = parse_request_policy(request)
        for cap in policy.shared_caps:
            plan.rationale += (
                f" Shared spending for {', '.join(cap.ad_ids)} is capped "
                f"at ${cap.max_spend_usd:.2f} effective {cap.effective_on}."
            )
        if policy.minimum_confirmed_outcomes:
            plan.rationale += (
                f" A placement must have at least "
                f"{policy.minimum_confirmed_outcomes} confirmed outcomes."
            )
        if policy.full_budget_reservation:
            plan.rationale += (
                f" Full-budget alternatives use whole projected outcomes "
                f"(rounded down) and net contribution after incentives "
                f"and reservation cost. Selected projected net contribution: "
                f"${optimization.projected_net_value or 0:.2f}."
            )
        return PlanningContext(
            metrics=metrics,
            eligibility=eligibility,
            optimization=optimization,
            ab_tests=ab_tests,
            plan=plan,
        )

    def build(
        self,
        evidence: EvidenceBundle,
        interpretation: RequestInterpretation,
    ) -> CampaignPlan:

        return self.prepare(
            evidence,
            interpretation,
        ).plan