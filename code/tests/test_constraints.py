
from pathlib import Path
import sys

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1]),
)

import pytest

from config import DATASET_DIR
from schemas.request import load_requests
from tools.evidence_retriever import EvidenceRetriever
from tools.metrics_calculator import (
    MetricsCalculator,
    PerformanceMetrics,
)
from planning.eligibility import (
    EligibilityEngine,
    EligibilityResult,
)
from planning.budget_optimizer import BudgetOptimizer


@pytest.fixture(scope="module")
def sample_case():

    requests = load_requests(
        DATASET_DIR / "sample_marketing_requests.csv"
    )

    request = next(
        item for item in requests
        if item.case_id == "case_01"
    )

    evidence = EvidenceRetriever().retrieve(request)

    metrics = MetricsCalculator().calculate(evidence)

    eligibility = EligibilityEngine().evaluate(
        evidence,
        metrics,
    )

    return request, evidence, metrics, eligibility


def test_boston_video_rejected(sample_case):

    _, _, _, eligibility = sample_case

    item = next(
        item for item in eligibility
        if item.ad_id == "ad_13"
        and item.scope_id == "scope_110"
    )

    assert not item.eligible


def test_boston_text_cap(sample_case):

    _, _, _, eligibility = sample_case

    item = next(
        item for item in eligibility
        if item.ad_id == "ad_12"
        and item.scope_id == "scope_110"
    )

    assert item.eligible
    assert item.max_spend_usd == pytest.approx(55)


def test_pending_seattle_text_rejected(sample_case):

    _, _, _, eligibility = sample_case

    item = next(
        item for item in eligibility
        if item.ad_id == "ad_12"
        and item.scope_id == "scope_29"
    )

    assert not item.eligible


def test_first_sample_allocation(sample_case):

    request, _, metrics, eligibility = sample_case

    result = BudgetOptimizer().optimize(
        request,
        metrics,
        eligibility,
    )

    allocations = {
        (
            item.ad_variant_id,
            item.scope.scope_id,
        ): item.allocation_usd
        for item in result.allocations
    }

    assert allocations == {
        ("ad_12", "scope_110"): 55,
        ("ad_13", "scope_29"): 110,
    }

    assert result.unallocated_budget_usd == pytest.approx(15)


def test_no_eligible_candidates(sample_case):

    request, _, metrics, _ = sample_case

    result = BudgetOptimizer().optimize(
        request,
        metrics,
        [],
    )

    assert not result.allocations
    assert result.unallocated_budget_usd == request.budget_usd


def test_shared_scope_cap(sample_case):

    request = sample_case[0].model_copy(
        update={"budget_usd": 100}
    )

    metrics = [
        PerformanceMetrics(
            ad_id="a1",
            scope_id="s1",
            outcomes_per_dollar=0.5,
        ),
        PerformanceMetrics(
            ad_id="a2",
            scope_id="s1",
            outcomes_per_dollar=0.25,
        ),
    ]

    eligibility = [
        EligibilityResult(
            ad_id="a1",
            scope_id="s1",
            eligible=True,
            max_spend_usd=40,
            scope_max_spend_usd=60,
        ),
        EligibilityResult(
            ad_id="a2",
            scope_id="s1",
            eligible=True,
            max_spend_usd=50,
            scope_max_spend_usd=60,
        ),
    ]

    result = BudgetOptimizer().optimize(
        request,
        metrics,
        eligibility,
    )

    allocations = {
        item.ad_variant_id: item.allocation_usd
        for item in result.allocations
    }

    assert allocations == {
        "a1": 40,
        "a2": 20,
    }

    assert result.unallocated_budget_usd == 40


def test_all_scored_budget_constraints():

    retriever = EvidenceRetriever()
    calculator = MetricsCalculator()
    engine = EligibilityEngine()
    optimizer = BudgetOptimizer()

    requests = load_requests(
        DATASET_DIR / "marketing_requests.csv"
    )

    for request in requests:

        evidence = retriever.retrieve(request)

        metrics = calculator.calculate(evidence)

        eligibility = engine.evaluate(
            evidence,
            metrics,
        )

        result = optimizer.optimize(
            request,
            metrics,
            eligibility,
        )

        eligible_map = {
            (item.ad_id, item.scope_id): item
            for item in eligibility
            if item.eligible
        }

        total = sum(
            item.allocation_usd
            for item in result.allocations
        )

        assert total <= request.budget_usd + 0.000001

        assert (
            total + result.unallocated_budget_usd
        ) == pytest.approx(request.budget_usd)

        scope_totals = {}

        for allocation in result.allocations:

            key = (
                allocation.ad_variant_id,
                allocation.scope.scope_id,
            )

            assert key in eligible_map

            candidate = eligible_map[key]

            assert allocation.allocation_usd <= (
                candidate.max_spend_usd + 0.000001
            )

            scope_id = allocation.scope.scope_id

            scope_totals[scope_id] = (
                scope_totals.get(scope_id, 0)
                + allocation.allocation_usd
            )

            assert scope_totals[scope_id] <= (
                candidate.scope_max_spend_usd
                + 0.000001
            )
