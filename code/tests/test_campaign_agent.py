import sys

from pathlib import Path

import pytest

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1]),
)

from config import SAMPLE_REQUESTS_FILE

from schemas.request import load_requests

from schemas.interpretation import (
    RequestInterpretation,
)

from schemas.reasoning import (
    ReasoningPatch,
    ExperimentProposal,
    ExperimentCostItem,
    PlacementRestriction,
    SensitivityScenario,
)

from tools.evidence_retriever import EvidenceRetriever

from agents.campaign_agent import CampaignAgent


class FakeLLM:

    def __init__(self):

        self.response = None

        self.calls = 0

        self.trace_logger = None

    def complete_json(self, **kwargs):

        self.calls += 1

        return self.response


@pytest.fixture(scope="module")
def bundles():

    requests = load_requests(
        SAMPLE_REQUESTS_FILE
    )[:2]

    retriever = EvidenceRetriever()

    return [
        retriever.retrieve(request)
        for request in requests
    ]


@pytest.fixture
def interpretations(bundles):

    return [
        RequestInterpretation(
            case_id=evidence.request.case_id,

            objective_description=(
                evidence.request.objective
            ),

            qualifying_outcome=(
                evidence.request.success_event
            ),
        )

        for evidence in bundles
    ]


@pytest.fixture
def agent():

    return CampaignAgent(
        llm_client=FakeLLM(),

        visual_analyzer=object(),

        model="mock-model",
    )


def test_batch_reasoning(
    agent,
    bundles,
    interpretations,
):

    agent.llm.response = {
        "patches": [
            {
                "case_id": evidence.request.case_id,

                "contextual_reasoning": (
                    "Review the qualifying outcome "
                    "and verified secondary limit."
                ),
            }

            for evidence in bundles
        ]
    }

    plans = agent.reason_batch(
        bundles,
        interpretations,
    )

    assert len(plans) == len(bundles)

    assert agent.llm.calls == 1

    for plan, evidence in zip(plans, bundles):

        assert plan.case_id == evidence.request.case_id

        assert (
            plan.total_allocated
            + plan.unallocated_budget_usd
        ) == pytest.approx(
            evidence.request.budget_usd
        )


def test_missing_patch_rejected(
    agent,
    bundles,
    interpretations,
):

    agent.llm.response = {
        "patches": []
    }

    with pytest.raises(ValueError):

        agent.reason_batch(
            bundles,
            interpretations,
        )


def test_unknown_source_rejected(
    agent,
    bundles,
    interpretations,
):

    evidence = bundles[0]

    context = agent.builder.prepare(
        evidence,
        interpretations[0],
    )

    patch = ReasoningPatch(
        case_id=evidence.request.case_id,

        evidence_refs=[
            {
                "source_id": "invented_source",

                "detail": "Unsupported claim",
            }
        ],
    )

    with pytest.raises(ValueError):

        agent.validate_patch(
            patch,
            evidence,
            context,
        )


def test_restriction_reoptimization(
    agent,
    bundles,
    interpretations,
):

    evidence = bundles[0]

    interpretation = interpretations[0]

    context = agent.builder.prepare(
        evidence,
        interpretation,
    )

    allocation = context.plan.allocations[0]

    restriction = PlacementRestriction(
        ad_id=allocation.ad_variant_id,

        scope_id=allocation.scope.scope_id,

        max_spend_usd=0,

        reason="Synthetic test restriction",

        source_ids=[
            evidence.request.case_id
        ],
    )

    patch = ReasoningPatch(
        case_id=evidence.request.case_id,

        restrictions=[restriction],
    )

    plan = agent.finalize(
        evidence,
        interpretation,
        context,
        patch,
    )

    assert all(
        not (
            item.ad_variant_id
            == allocation.ad_variant_id

            and item.scope.scope_id
            == allocation.scope.scope_id
        )

        for item in plan.allocations
    )

    assert (
        plan.total_allocated
        + plan.unallocated_budget_usd
    ) == pytest.approx(
        evidence.request.budget_usd
    )


def test_experiment_cost(
    agent,
    bundles,
    interpretations,
):

    evidence = bundles[0]

    plan = agent.builder.build(
        evidence,
        interpretations[0],
    )

    proposal = ExperimentProposal(
        arms=["Control", "Treatment"],

        varied=["Opening"],

        held_fixed=["Audience", "Offer"],

        decision_rule="Improve the primary metric and pass the secondary limit.",

        cost_items=[
            ExperimentCostItem(
                description="Two arms",

                quantity=2,

                unit_price_usd=10,
            ),

            ExperimentCostItem(
                description="One-time editing fee",

                quantity=1,

                unit_price_usd=5,
            ),
        ],

        cost_complete=True,

        source_ids=[
            evidence.request.case_id
        ],
    )

    comparison = agent.build_proposal(
        evidence.request,
        plan,
        proposal,
        cost_requested=True,
    )

    assert comparison.estimated_cost_usd == 25

    assert (
        comparison.available_for_test_usd
        == plan.unallocated_budget_usd
    )

    assert comparison.fits_budget == (
        25 <= plan.unallocated_budget_usd
    )


def test_incomplete_experiment_cost(
    agent,
    bundles,
    interpretations,
):

    evidence = bundles[0]

    plan = agent.builder.build(
        evidence,
        interpretations[0],
    )

    proposal = ExperimentProposal(
        arms=["Control", "Treatment"],

        varied=["CTA"],

        held_fixed=["Audience"],

        decision_rule="Improve confirmed outcomes.",

        cost_complete=False,

        source_ids=[
            evidence.request.case_id
        ],
    )

    comparison = agent.build_proposal(
        evidence.request,
        plan,
        proposal,
        cost_requested=True,
    )

    assert comparison.estimated_cost_usd is None

    assert comparison.fits_budget is None


def test_deadline_feasibility(
    agent,
    bundles,
    interpretations,
):

    evidence = bundles[0]

    plan = agent.builder.build(
        evidence,
        interpretations[0],
    )

    proposal = ExperimentProposal(
        arms=["Control", "Treatment"],

        varied=["Image"],

        held_fixed=["CTA"],

        decision_rule="Improve the qualifying result.",

        delivery_days=2,

        reporting_days=7,

        deadline=evidence.request.as_of,

        source_ids=[
            evidence.request.case_id
        ],
    )

    comparison = agent.build_proposal(
        evidence.request,
        plan,
        proposal,
    )

    assert comparison.fits_deadline is False


def test_sensitivity_calculation(
    agent,
    bundles,
    interpretations,
):

    evidence = bundles[0]

    plan = agent.builder.build(
        evidence,
        interpretations[0],
    )

    metric = next(
        item

        for item in plan.decision_metrics

        if item.secondary is not None

        and item.secondary.status == "confirmed"

        and item.secondary_numerator is not None

        and item.secondary_denominator is not None

        and (
            item.secondary_numerator
            < item.secondary_denominator
        )
    )

    scenario = SensitivityScenario(
        ad_id=metric.ad_variant_id,

        scope_id=metric.scope.scope_id,

        description="One extra numerator event",

        numerator_delta=1,

        denominator_delta=0,

        source_ids=[
            evidence.request.case_id
        ],
    )

    agent.apply_sensitivity(
        plan,
        scenario,
    )

    result = metric.sensitivity[0]

    expected = (
        (metric.secondary_numerator + 1)
        / metric.secondary_denominator
        * 100
    )

    assert result["value"] == pytest.approx(
        expected
    )

    assert result["status"] == "projected"


def test_uncertainty_interval(
    agent,
    bundles,
    interpretations,
):

    plan = agent.builder.build(
        bundles[0],
        interpretations[0],
    )

    agent.apply_uncertainty(plan)

    intervals = [
        metric.uncertainty

        for metric in plan.decision_metrics

        if metric.uncertainty is not None
    ]

    assert intervals

    for interval in intervals:

        assert (
            0
            <= interval["lower_bound"]
            <= interval["upper_bound"]
            <= 100
        )