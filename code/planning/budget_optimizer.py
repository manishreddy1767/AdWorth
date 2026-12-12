
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_DOWN

from scipy.optimize import linprog

from schemas.campaign_plan import Allocation, Scope
from schemas.request import CampaignRequest
from planning.eligibility import EligibilityResult
from tools.metrics_calculator import PerformanceMetrics


@dataclass
class OptimizationResult:
    allocations: list[Allocation] = field(default_factory=list)

    unallocated_budget_usd: float = 0.0
    projected_outcomes: float = 0.0
    projected_net_value: float | None = None

    status: str = "success"
    warnings: list[str] = field(default_factory=list)


class BudgetOptimizer:

    @staticmethod
    def floor_money(value):
        return float(
            Decimal(str(max(0, value))).quantize(
                Decimal("0.01"),
                rounding=ROUND_DOWN,
            )
        )

    def optimize(
        self,
        request: CampaignRequest,
        metrics: list[PerformanceMetrics],
        eligibility: list[EligibilityResult],
    ) -> OptimizationResult:

        result = OptimizationResult(
            unallocated_budget_usd=request.budget_usd
        )

        metric_map = {
            (item.ad_id, item.scope_id): item
            for item in metrics
        }

        candidates = []
        coefficients = []

        for item in eligibility:

            if not item.eligible:
                continue

            metric = metric_map.get(
                (item.ad_id, item.scope_id)
            )

            if metric is None:
                continue

            if item.max_spend_usd <= 0:
                continue

            if request.objective == "net_value":

                if (
                    metric.primary_value is None
                    or metric.spend_usd <= 0
                ):
                    continue

                coefficient = (
                    metric.primary_value
                    / metric.spend_usd
                )

            else:
                coefficient = metric.outcomes_per_dollar

            if coefficient is None or coefficient <= 0:
                continue

            candidates.append(item)
            coefficients.append(coefficient)

        if not candidates:
            result.status = "no_eligible_candidates"

            result.warnings.append(
                "No eligible advertisements with supported efficiency"
            )

            return result

        n = len(candidates)

        # Total campaign budget constraint.
        A_ub = [[1.0] * n]
        b_ub = [request.budget_usd]

        # Shared scope budget constraints.
        scope_groups = defaultdict(list)

        for index, item in enumerate(candidates):
            scope_groups[item.scope_id].append(index)

        for scope_id, indices in scope_groups.items():

            row = [0.0] * n

            for index in indices:
                row[index] = 1.0

            scope_cap = min(
                candidates[index].scope_max_spend_usd
                for index in indices
            )

            A_ub.append(row)
            b_ub.append(scope_cap)

        # Individual ad-scope spending constraints.
        bounds = [
            (0, item.max_spend_usd)
            for item in candidates
        ]

        # linprog minimizes, so negate the benefits.
        solution = linprog(
            c=[-value for value in coefficients],
            A_ub=A_ub,
            b_ub=b_ub,
            bounds=bounds,
            method="highs",
        )

        if not solution.success:

            result.status = "optimization_failed"

            result.warnings.append(
                str(solution.message)
            )

            return result

        if request.objective == "net_value":
            result.projected_net_value = 0.0

        for index, amount in enumerate(solution.x):

            candidate = candidates[index]

            amount = self.floor_money(
                min(
                    amount,
                    candidate.max_spend_usd,
                )
            )

            if amount <= 0:
                continue

            metric = metric_map[
                (
                    candidate.ad_id,
                    candidate.scope_id,
                )
            ]

            result.allocations.append(
                Allocation(
                    ad_variant_id=candidate.ad_id,
                    scope=Scope(
                        scope_id=candidate.scope_id
                    ),
                    allocation_usd=amount,
                )
            )

            result.projected_outcomes += (
                amount
                * metric.outcomes_per_dollar
            )

            if result.projected_net_value is not None:

                result.projected_net_value += (
                    amount
                    * coefficients[index]
                )

        allocated = sum(
            Decimal(str(item.allocation_usd))
            for item in result.allocations
        )

        remaining = (
            Decimal(str(request.budget_usd))
            - allocated
        )

        result.unallocated_budget_usd = float(
            max(Decimal("0"), remaining)
        )

        result.projected_outcomes = round(
            result.projected_outcomes,
            4,
        )

        if result.projected_net_value is not None:

            result.projected_net_value = round(
                result.projected_net_value,
                2,
            )

        return result
