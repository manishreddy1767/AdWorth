import json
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

from tools.evidence_retriever import EvidenceRetriever

from planning.plan_builder import PlanBuilder


@pytest.fixture(scope="module")
def evidence():

    requests = load_requests(
        SAMPLE_REQUESTS_FILE
    )

    return EvidenceRetriever().retrieve(
        requests[0]
    )


@pytest.fixture
def interpretation(evidence):

    request = evidence.request

    return RequestInterpretation(
        case_id=request.case_id,
        objective_description=request.objective,
        qualifying_outcome=request.success_event,
    )


@pytest.fixture
def context(evidence, interpretation):

    return PlanBuilder().prepare(
        evidence,
        interpretation,
    )


def test_plan_case_id(context, evidence):

    assert (
        context.plan.case_id
        == evidence.request.case_id
    )


def test_budget_reconciliation(context, evidence):

    assert (
        context.plan.total_allocated
        + context.plan.unallocated_budget_usd
    ) == pytest.approx(
        evidence.request.budget_usd
    )


def test_allocations_are_eligible(context):

    eligible = {
        (
            item.ad_id,
            item.scope_id,
        )

        for item in context.eligibility

        if item.eligible
    }

    for allocation in context.plan.allocations:

        assert (
            allocation.ad_variant_id,
            allocation.scope.scope_id,
        ) in eligible


def test_evidence_references(context, evidence):

    valid_ids = evidence.source_ids()

    references = [
        item.source_id
        for item in context.plan.evidence_refs
    ]

    assert references

    assert len(references) == len(
        set(references)
    )

    assert set(references).issubset(
        valid_ids
    )


def test_decision_metrics_preserved(context):

    assert len(
        context.plan.decision_metrics
    ) == len(
        context.metrics
    )


def test_ab_comparisons_preserved(context):

    assert len(
        context.plan.comparisons
    ) == len(
        context.ab_tests
    )

    for comparison in context.plan.comparisons:

        assert comparison.status == "analyzed"

        assert comparison.comparison_id

        assert comparison.finding


def test_csv_serialization(context):

    row = context.plan.to_csv_row()

    assert len(row) == 8

    for key, value in row.items():

        if key.endswith("_json"):

            objects = json.loads(value)

            assert isinstance(objects, list)

            assert all(
                isinstance(item, dict)
                for item in objects
            )


def test_forecast_status(
    evidence,
    interpretation,
):

    interpretation.forecast_required = True

    plan = PlanBuilder().build(
        evidence,
        interpretation,
    )

    funded = {
        (
            item.ad_variant_id,
            item.scope.scope_id,
        )

        for item in plan.allocations
    }

    assert funded

    for metric in plan.decision_metrics:

        key = (
            metric.ad_variant_id,
            metric.scope.scope_id,
        )

        if key in funded:

            assert metric.projected_outcomes is not None

            assert (
                metric.projected_outcomes.status
                == "projected"
            )

        else:

            assert metric.projected_outcomes is None


def test_case_id_mismatch(
    evidence,
    interpretation,
):

    interpretation.case_id = "invalid_case"

    with pytest.raises(ValueError):

        PlanBuilder().build(
            evidence,
            interpretation,
        )


def test_all_sample_plans():

    requests = load_requests(
        SAMPLE_REQUESTS_FILE
    )

    retriever = EvidenceRetriever()

    builder = PlanBuilder()

    for request in requests:

        evidence = retriever.retrieve(
            request
        )

        interpretation = RequestInterpretation(
            case_id=request.case_id,

            objective_description=(
                request.objective
            ),

            qualifying_outcome=(
                request.success_event
            ),
        )

        plan = builder.build(
            evidence,
            interpretation,
        )

        assert (
            plan.case_id
            == request.case_id
        )

        assert (
            plan.total_allocated
            + plan.unallocated_budget_usd
        ) == pytest.approx(
            request.budget_usd
        )

        assert plan.unallocated_budget_usd >= 0