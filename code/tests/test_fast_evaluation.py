import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agents.evaluator_agent import EvaluatorAgent
from evaluation.report_writer import EvaluationReportWriter
from schemas.evaluation_result import EvaluationIssue


class FakeChecks:
    def evaluate(self, plan, context):
        flags = dict(budget_valid=True, eligibility_valid=True,
                     constraints_valid=True, citations_valid=True)
        if context.get("invalid"):
            flags["budget_valid"] = False
        return {"flags": flags, "issues": [
            EvaluationIssue(category="budget", severity="critical", description="invalid")
        ] if context.get("invalid") else [], "source_index": {}}


class FakeClient:
    def __init__(self):
        self.calls = []

    def complete_json(self, **kwargs):
        data = json.loads(kwargs["messages"][1]["content"])
        ids = [case["case_id"] for case in data["cases"]]
        self.calls.append(ids)
        return {"evaluations": [
            dict(case_id=i, evidence_score=1, reasoning_score=1, decision_score=1,
                 issues=[], summary="mock semantic result") for i in ids
        ]}


class Agent(EvaluatorAgent):
    def prepare_case(self, plan, case_context, checks):
        return {"case_id": plan.case_id}


class FastEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient()
        self.agent = Agent(self.client, deterministic_evaluator=FakeChecks())
        self.plans = [SimpleNamespace(case_id="a"), SimpleNamespace(case_id="b")]
        self.context = {"a": {}, "b": {"invalid": True}}

    def test_deterministic_mode_zero_calls(self):
        with patch.dict(os.environ, {"ADWORTH_EVAL_MODE": "deterministic"}):
            outcomes = self.agent.evaluate_batch(self.plans, self.context)
        self.assertEqual(self.client.calls, [])
        self.assertEqual([o.verdict for o in outcomes], ["pass", "fail"])
        self.assertTrue(all(not o.semantic_evaluated for o in outcomes))

    def test_hybrid_routes_only_risky_case(self):
        with patch.dict(os.environ, {"ADWORTH_EVAL_MODE": "hybrid",
                                     "ADWORTH_SEMANTIC_SAMPLE_RATE": "0"}):
            outcomes = self.agent.evaluate_batch(self.plans, self.context)
        self.assertEqual(self.client.calls, [["b"]])
        self.assertEqual([o.semantic_evaluated for o in outcomes], [False, True])
        self.assertEqual([o.verdict for o in outcomes], ["pass", "fail"])
        with tempfile.TemporaryDirectory() as directory:
            filename = Path(directory) / "report.md"
            EvaluationReportWriter().write(outcomes, filename, ["a", "b"])
            report = filename.read_text(encoding="utf-8")
            self.assertIn("Deterministic only: 1", report)
            self.assertIn("Semantic + deterministic: 1", report)

    def test_full_mode_unchanged(self):
        with patch.dict(os.environ, {"ADWORTH_EVAL_MODE": "full"}):
            outcomes = self.agent.evaluate_batch(self.plans, self.context)
        self.assertEqual(self.client.calls, [["a", "b"]])
        self.assertTrue(all(o.semantic_evaluated for o in outcomes))

if __name__ == "__main__":
    unittest.main()
