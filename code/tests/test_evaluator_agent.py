import sys

from pathlib import Path

import pytest

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1]),
)

from config import SAMPLE_REQUESTS_FILE

from schemas.request import load_requests
from schemas.evidence import EvidenceReference
from schemas.interpretation import RequestInterpretation
from schemas.reasoning import ReasoningPatch

from tools.evidence_retriever import EvidenceRetriever

from planning.plan_builder import PlanBuilder

from evaluation.deterministic_evaluator import (
    DeterministicEvaluator,
)

from evaluation.report_writer import (
    EvaluationReportWriter,
)

from agents.evaluator_agent import (
    EvaluatorAgent,
    SemanticEvaluation,
)


class FakeLLM:

    trace_logger = None

    def __init__(self):

        self.response = None

        self.calls = 0

    def complete_json(self, **kwargs):

        self.calls += 1

        return self.response


@pytest.fixture
def sample_case():

    request = load_requests(
        SAMPLE_REQUESTS_FILE
    )[0]

    evidence = EvidenceRetriever().retrieve(
        request
    )

    interpretation = RequestInterpretation(
        case_id=request.case_id,

        objective_description=request.objective,

        qualifying_outcome=request.success_event,
    )

    plan = PlanBuilder().build(
        evidence,
        interpretation,
    )

    context = {
        "evidence": evidence,

        "interpretation": interpretation,

        "patch": ReasoningPatch(
            case_id=request.case_id
        ),

        "creative_observations": [],
    }

    return plan, context


def test_valid_plan(sample_case):

    plan, context = sample_case

    result = DeterministicEvaluator().evaluate(
        plan,
        context,
    )

    assert all(
        result["flags"].values()
    )

    assert not result["issues"]


def test_invalid_budget(sample_case):

    plan, context = sample_case

    plan.allocations[0].allocation_usd += (
        context["evidence"].request.budget_usd
    )

    result = DeterministicEvaluator().evaluate(
        plan,
        context,
    )

    assert result["flags"]["budget_valid"] is False


def test_invalid_placement(sample_case):

    plan, context = sample_case

    plan.allocations[0].ad_variant_id = (
        "invalid_advertisement"
    )

    result = DeterministicEvaluator().evaluate(
        plan,
        context,
    )

    assert (
        result["flags"]["eligibility_valid"]
        is False
    )


def test_unknown_citation(sample_case):

    plan, context = sample_case

    plan.evidence_refs.append(
        EvidenceReference(
            source_id="invented_source",

            detail="Unsupported evidence.",
        )
    )

    result = DeterministicEvaluator().evaluate(
        plan,
        context,
    )

    assert (
        result["flags"]["citations_valid"]
        is False
    )


def test_changed_metric(sample_case):

    plan, context = sample_case

    metric = next(
        item

        for item in plan.decision_metrics

        if item.primary.value is not None
    )

    metric.primary.value += 10

    result = DeterministicEvaluator().evaluate(
        plan,
        context,
    )

    assert any(
        issue.category == "metrics"

        for issue in result["issues"]
    )


def test_missing_citation(sample_case):

    plan, context = sample_case

    plan.evidence_refs = []

    result = DeterministicEvaluator().evaluate(
        plan,
        context,
    )

    assert (
        result["flags"]["citations_valid"]
        is False
    )


def test_hybrid_evaluator(sample_case,monkeypatch):
    monkeypatch.setenv(
        "ADWORTH_EVAL_MODE",
        "full",
    )

    plan, context = sample_case

    client = FakeLLM()

    client.response = {
        "evaluations": [
            {
                "case_id": plan.case_id,

                "evidence_score": 1.0,

                "reasoning_score": 0.9,

                "decision_score": 1.0,

                "issues": [],

                "summary": (
                    "Mock semantic evaluation passed."
                ),
            }
        ]
    }

    evaluator = EvaluatorAgent(
        llm_client=client,

        model="mock-evaluator",
    )

    result = evaluator.evaluate(
        plan,
        context,
    )

    assert result.verdict == "pass"

    assert result.overall_score == pytest.approx(
        0.97
    )

    assert client.calls == 1


def test_critical_failure_overrides_model(sample_case):

    plan, context = sample_case

    plan.unallocated_budget_usd += 100

    checks = DeterministicEvaluator().evaluate(
        plan,
        context,
    )

    semantic = SemanticEvaluation(
        case_id=plan.case_id,

        evidence_score=1,

        reasoning_score=1,

        decision_score=1,

        summary="Mock model incorrectly approved.",
    )

    result = EvaluatorAgent.combine(
        semantic,
        checks,
    )

    assert result.verdict == "fail"

    assert result.decision_score == 0


def test_report_writer(
    sample_case,
    tmp_path,
):

    plan, context = sample_case

    checks = DeterministicEvaluator().evaluate(
        plan,
        context,
    )

    semantic = SemanticEvaluation(
        case_id=plan.case_id,

        evidence_score=1,

        reasoning_score=1,

        decision_score=1,

        summary="Mock evaluation.",
    )

    result = EvaluatorAgent.combine(
        semantic,
        checks,
    )

    path = tmp_path / "evaluation.md"

    EvaluationReportWriter().write(
        [result],

        path,

        expected_case_ids=[
            plan.case_id
        ],
    )

    assert path.exists()

    content = path.read_text(
        encoding="utf-8"
    )

    assert plan.case_id in content

    assert "Per-case results" in content

    assert "Detailed case evaluations" in content