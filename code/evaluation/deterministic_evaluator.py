from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import isclose, isfinite

from planning.plan_builder import PlanBuilder
from planning.request_policy import allocation_violations, parse_request_policy
from schemas.evaluation_result import EvaluationIssue


class DeterministicEvaluator:

    def __init__(self):

        self.builder = PlanBuilder()

    @staticmethod
    def equal_number(first, second):

        if first is None or second is None:

            return first is None and second is None

        return isclose(
            first,
            second,
            abs_tol=0.000001,
            rel_tol=0.000001,
        )

    def evaluate(
        self,
        plan,
        case_context,
    ):

        evidence = case_context["evidence"]
        interpretation = case_context["interpretation"]
        patch = case_context["patch"]

        request = evidence.request

        issues = []

        flags = {
            "budget_valid": True,
            "eligibility_valid": True,
            "constraints_valid": True,
            "citations_valid": True,
        }

        def issue(
            category,
            description,
            severity="critical",
            source_ids=None,
            flag=None,
        ):

            if flag:
                flags[flag] = False

            issues.append(
                EvaluationIssue(
                    category=category,
                    severity=severity,
                    description=description,
                    source_ids=source_ids or [],
                )
            )

        context = self.builder.prepare(
            evidence,
            interpretation,
            restrictions=patch.restrictions,
        )

        expected_plan = context.plan

        for violation in allocation_violations(request, plan.allocations):
            issue(
                "constraints", violation,
                source_ids=[request.case_id], flag="constraints_valid"
            )

        candidates = {
            (item.ad_id, item.scope_id): item

            for item in context.eligibility
        }

        historical_metrics = {
            (item.ad_id, item.scope_id): item

            for item in context.metrics
        }

        if plan.case_id != request.case_id:

            issue(
                "case_identity",
                "Plan case ID does not match the request.",
            )

        # ------------------------------------------------
        # Budget reconciliation
        # ------------------------------------------------

        total_allocated = sum(
            Decimal(str(item.allocation_usd))
            for item in plan.allocations
        )

        budget = Decimal(str(request.budget_usd))

        remaining = Decimal(
            str(plan.unallocated_budget_usd)
        )

        tolerance = Decimal("0.000001")

        if total_allocated > budget + tolerance:

            issue(
                "budget",
                "Total allocations exceed the campaign budget.",
                flag="budget_valid",
            )

        if abs(
            total_allocated + remaining - budget
        ) > tolerance:

            issue(
                "budget",
                "Allocated and unallocated funds do not reconcile.",
                flag="budget_valid",
            )

        if remaining < 0:

            issue(
                "budget",
                "Unallocated budget is negative.",
                flag="budget_valid",
            )

        # ------------------------------------------------
        # Placement eligibility and spending limits
        # ------------------------------------------------

        seen = set()

        scope_totals = defaultdict(float)
        scope_caps = {}

        funded_benefit = 0.0

        for allocation in plan.allocations:

            key = (
                allocation.ad_variant_id,
                allocation.scope.scope_id,
            )

            amount = allocation.allocation_usd

            if (
                not isfinite(amount)
                or amount <= 0
            ):

                issue(
                    "budget",
                    f"Invalid allocation amount for {key}.",
                    flag="budget_valid",
                )

                continue

            if key in seen:

                issue(
                    "budget",
                    f"Duplicate allocation for {key}.",
                    flag="budget_valid",
                )

            seen.add(key)

            candidate = candidates.get(key)

            if candidate is None or not candidate.eligible:

                issue(
                    "eligibility",
                    f"Ineligible placement funded: {key}.",
                    flag="eligibility_valid",
                )

                continue

            if amount > candidate.max_spend_usd + 0.000001:

                issue(
                    "constraints",
                    f"Advertisement spending cap exceeded: {key}.",
                    source_ids=candidate.source_ids,
                    flag="constraints_valid",
                )

            metric = historical_metrics[key]

            if (
                metric.primary_status != "confirmed"
                or metric.primary_value is None
            ):

                issue(
                    "constraints",
                    f"Unconfirmed primary metric funded: {key}.",
                    flag="constraints_valid",
                )

            if request.secondary_metric:

                if (
                    metric.secondary_status != "confirmed"

                    or metric.secondary_meets_limit is not True
                ):

                    issue(
                        "constraints",
                        f"Secondary limit not established or failed: {key}.",
                        source_ids=metric.source_ids,
                        flag="constraints_valid",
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

            if request.objective == "net_value":

                if (
                    metric.primary_value is not None
                    and metric.spend_usd > 0
                ):

                    funded_benefit += (
                        amount
                        * metric.primary_value
                        / metric.spend_usd
                    )

            elif metric.outcomes_per_dollar is not None:

                funded_benefit += (
                    amount
                    * metric.outcomes_per_dollar
                )

        for scope_id, amount in scope_totals.items():

            if amount > scope_caps[scope_id] + 0.000001:

                issue(
                    "constraints",
                    f"Shared scope cap exceeded: {scope_id}.",
                    source_ids=[scope_id],
                    flag="constraints_valid",
                )

        # ------------------------------------------------
        # Objective alignment
        # ------------------------------------------------

        if parse_request_policy(request).full_budget_reservation:
            forecasts = {
                (row["ad_id"], row["scope_id"]): row["net_value"]
                for row in context.optimization.reservation_forecasts
            }
            funded_benefit = sum(
                forecasts.get((item.ad_variant_id, item.scope.scope_id), 0.0)
                for item in plan.allocations
            )

        if request.objective == "net_value":

            optimum = (
                context.optimization.projected_net_value
                or 0
            )

        else:

            optimum = (
                context.optimization.projected_outcomes
            )

        if funded_benefit + 0.02 < optimum:

            issue(
                "optimization",
                (
                    "Allocation achieves a lower estimated "
                    "objective value than the constrained optimizer."
                ),
                severity="major",
            )

        # ------------------------------------------------
        # Decision metric correctness
        # ------------------------------------------------

        expected_metrics = {
            (
                item.ad_variant_id,
                item.scope.scope_id,
            ): item

            for item in expected_plan.decision_metrics
        }

        actual_metrics = {}

        historical_fields = [
            "primary",
            "secondary",
            "spend_usd",
            "qualifying_outcomes",
            "secondary_numerator",
            "secondary_denominator",
            "projected_outcomes",
            "projected_net_value",
        ]

        for metric in plan.decision_metrics:

            key = (
                metric.ad_variant_id,
                metric.scope.scope_id,
            )

            if key in actual_metrics:

                issue(
                    "metrics",
                    f"Duplicate decision metric: {key}.",
                )

            actual_metrics[key] = metric

            expected = expected_metrics.get(key)

            if expected is None:

                issue(
                    "metrics",
                    f"Unsupported metric placement: {key}.",
                )

                continue

            for field in historical_fields:

                if (
                    getattr(metric, field)
                    != getattr(expected, field)
                ):

                    issue(
                        "metrics",
                        f"Incorrect {field} for {key}.",
                    )

            # Independently verify rate arithmetic.

            if (
                metric.secondary is not None

                and metric.secondary.status == "confirmed"
            ):

                numerator = metric.secondary_numerator
                denominator = metric.secondary_denominator

                if (
                    numerator is None
                    or denominator is None
                    or denominator <= 0
                ):

                    issue(
                        "metrics",
                        f"Invalid secondary counts for {key}.",
                    )

                else:

                    actual_rate = (
                        numerator / denominator * 100
                    )

                    if not self.equal_number(
                        actual_rate,
                        metric.secondary.value,
                    ):

                        issue(
                            "metrics",
                            f"Incorrect secondary rate arithmetic: {key}.",
                        )

            # Independently verify sensitivity arithmetic.

            for scenario in metric.sensitivity:

                if scenario["status"] != "projected":
                    continue

                numerator = scenario["numerator"]
                denominator = scenario["denominator"]

                if (
                    numerator is None
                    or denominator is None
                    or denominator <= 0
                    or numerator < 0
                    or numerator > denominator
                ):

                    issue(
                        "sensitivity",
                        f"Invalid scenario counts: {key}.",
                    )

                    continue

                rate = (
                    numerator / denominator * 100
                )

                if not self.equal_number(
                    rate,
                    scenario["value"],
                ):

                    issue(
                        "sensitivity",
                        f"Incorrect scenario rate: {key}.",
                    )

                if metric.secondary is not None:

                    meets = self.builder.calculator.check_limit(
                        rate,
                        metric.secondary.operator,
                        metric.secondary.limit,
                    )

                    if meets != scenario["meets_limit"]:

                        issue(
                            "sensitivity",
                            f"Incorrect scenario limit check: {key}.",
                        )

        if set(actual_metrics) != set(expected_metrics):

            issue(
                "metrics",
                "Decision metric coverage is incomplete.",
                severity="major",
            )

        # ------------------------------------------------
        # Evidence references and temporal cutoff
        # ------------------------------------------------

        source_index = self.builder.build_source_index(
            evidence
        )

        references = [
            item.source_id
            for item in plan.evidence_refs
        ]

        unknown = set(references) - set(source_index)

        if unknown:

            issue(
                "citations",
                f"Unknown or unavailable evidence IDs: {sorted(unknown)}.",
                flag="citations_valid",
            )

        if len(references) != len(set(references)):

            issue(
                "citations",
                "Duplicate evidence references.",
                severity="minor",
                flag="citations_valid",
            )

        required = {
            item.source_id

            for item in expected_plan.evidence_refs
        }

        for recommendation in plan.creative_recommendations:

            required.add(recommendation.source_id)

        for proposal in patch.proposed_experiments:

            required.update(proposal.source_ids)

        for scenario in patch.sensitivity_scenarios:

            required.update(scenario.source_ids)

        missing = required - set(references)

        if missing:

            issue(
                "citations",
                f"Required evidence references missing: {sorted(missing)}.",
                severity="major",
                flag="citations_valid",
            )

        cutoff = request.as_of.isoformat()

        view = evidence.comparison_view()

        for records in [
            view.outcome_reports,
            view.secondary_reports,
            evidence.peer_outcome_reports,
            evidence.peer_secondary_reports,
            evidence.ab_tests,
            evidence.ad_limits,
            evidence.video_segments,
        ]:

            if any(
                record["reported_on"] > cutoff

                for record in records
            ):

                issue(
                    "temporal_integrity",
                    "Evidence contains a report after the cutoff.",
                    flag="citations_valid",
                )

        for records in [
            view.deliveries,
            evidence.peer_deliveries,
        ]:

            if any(
                record["delivery_date"] > cutoff

                for record in records
            ):

                issue(
                    "temporal_integrity",
                    "Evidence contains delivery after the cutoff.",
                    flag="citations_valid",
                )

        # ------------------------------------------------
        # Completed comparisons
        # ------------------------------------------------

        actual_comparisons = {
            item.comparison_id: item

            for item in plan.comparisons

            if item.status == "analyzed"
        }

        expected_comparisons = {
            item.comparison_id: item

            for item in expected_plan.comparisons

            if item.status == "analyzed"
        }

        if actual_comparisons != expected_comparisons:

            issue(
                "comparisons",
                "Completed comparison findings are missing or changed.",
                severity="major",
            )

        # ------------------------------------------------
        # Proposed experiments
        # ------------------------------------------------

        proposed = [
            item

            for item in plan.comparisons

            if item.status == "proposed"
        ]

        if (
            interpretation.experiment_proposal_required

            and not proposed
        ):

            issue(
                "experiments",
                "The requested experiment was not proposed.",
                severity="major",
            )

        if (
            len(proposed)
            != len(patch.proposed_experiments)
        ):

            issue(
                "experiments",
                "Proposed experiment coverage differs from reasoning patch.",
                severity="major",
            )

        for comparison, proposal in zip(
            proposed,
            patch.proposed_experiments,
        ):

            if comparison.comparison_id is not None:

                issue(
                    "experiments",
                    "A proposed experiment has an existing comparison ID.",
                )

            if len(set(comparison.arms)) < 2:

                issue(
                    "experiments",
                    "Proposed experiment has fewer than two distinct arms.",
                )

            if (
                proposal.cost_complete
                and proposal.cost_items
            ):

                expected_cost = sum(
                    Decimal(str(item.quantity))
                    * Decimal(str(item.unit_price_usd))

                    for item in proposal.cost_items
                )

                expected_cost = float(
                    expected_cost.quantize(
                        Decimal("0.01"),
                        rounding=ROUND_HALF_UP,
                    )
                )

                if not self.equal_number(
                    expected_cost,
                    comparison.estimated_cost_usd,
                ):

                    issue(
                        "experiment_cost",
                        "Experiment cost arithmetic is incorrect.",
                    )

                expected_fit = (
                    expected_cost
                    <= plan.unallocated_budget_usd
                )

                if comparison.fits_budget != expected_fit:

                    issue(
                        "experiment_cost",
                        "Experiment budget feasibility is incorrect.",
                    )

            elif comparison.estimated_cost_usd is not None:

                issue(
                    "experiment_cost",
                    "A cost is claimed despite incomplete pricing evidence.",
                )

            if comparison.available_for_test_usd is not None:

                if not self.equal_number(
                    comparison.available_for_test_usd,
                    plan.unallocated_budget_usd,
                ):

                    issue(
                        "experiment_cost",
                        "Available experiment budget does not match remaining rollout funds.",
                    )

            if (
                proposal.deadline is not None

                and proposal.delivery_days is not None

                and proposal.reporting_days is not None
            ):

                start = max(
                    request.as_of,
                    proposal.start_date or request.as_of,
                )

                result_date = start + timedelta(
                    days=(
                        proposal.delivery_days
                        + proposal.reporting_days
                    )
                )

                expected_fit = (
                    result_date <= proposal.deadline
                )

                if comparison.fits_deadline != expected_fit:

                    issue(
                        "experiment_timing",
                        "Experiment deadline feasibility is incorrect.",
                    )

        return {
            "flags": flags,

            "issues": issues,

            "source_index": source_index,

            "expected_plan": expected_plan,
        }