import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import SAMPLE_REQUESTS_FILE
from main import run_pipeline
from schemas.request import load_requests
from schemas.campaign_plan import CampaignPlan
from schemas.evaluation_result import EvaluationResult, EvaluationIssue
from planning.repair_policy import improved


def result(case, verdict, score, valid=True):
    return EvaluationResult(case_id=case, verdict=verdict,
                            evidence_score=score, reasoning_score=score, decision_score=score,
                            budget_valid=valid, eligibility_valid=True, constraints_valid=True,
                            citations_valid=True, summary="test",
                            issues=[] if verdict == "pass" else [
                                EvaluationIssue(category="reasoning", severity="major",
                                                description="synthetic unsupported claim")])


class Campaign:
    def __init__(self, mode="improve"):
        self.mode = mode
        self.calls = []
        self.repairs = []
        self.last_batch = {}
        self.events = []

    def plans(self, requests, label):
        self.last_batch = {r.case_id: {} for r in requests}
        return [CampaignPlan(case_id=r.case_id, unallocated_budget_usd=r.budget_usd,
                             rationale=label) for r in requests]

    def run_batch(self, requests):
        self.calls.append([r.case_id for r in requests])
        if self.mode == "split" and len(requests) > 1:
            raise ValueError("synthetic response validation")
        return self.plans(requests, "original")

    def repair_batch(self, requests, prior, evaluations):
        ids = [r.case_id for r in requests]
        self.repairs.append(ids)
        assert set(ids) == set(prior) == set(evaluations)
        if self.mode == "interrupt":
            raise RuntimeError("synthetic API failure")
        if self.mode == "invalid":
            raise ValueError("malformed repair")
        return self.plans(requests, self.mode)

    def trace(self, case, event, data):
        self.events.append((case, event, data))


class Evaluator:
    def __init__(self, initial_pass=False):
        self.initial_pass = initial_pass

    def evaluate_batch(self, plans, contexts):
        return [result(p.case_id, "pass", 1) if p.rationale == "improve" or self.initial_pass
                else result(p.case_id, "review", .9, False) if p.rationale == "regress"
                else result(p.case_id, "fail", .5) for p in plans]


class RepairPipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.requests = load_requests(SAMPLE_REQUESTS_FILE)[:2]

    def checkpoint(self):
        return json.loads((self.directory / "checkpoint.json").read_text())

    def test_improvement_and_resume(self):
        a = Campaign()
        plans, evaluations = run_pipeline(self.requests, a, Evaluator(), self.directory,
                                          repair_attempts=2)
        self.assertTrue(all(e.verdict == "pass" for e in evaluations))
        self.assertTrue(all(p.rationale == "improve" for p in plans))
        self.assertEqual(len(a.repairs), 1)
        b = Campaign()
        run_pipeline(self.requests, b, Evaluator(), self.directory, repair_attempts=2)
        self.assertEqual(b.calls + b.repairs, [])

    def test_no_hard_regression(self):
        a = Campaign("regress")
        plans, evaluations = run_pipeline(self.requests, a, Evaluator(), self.directory,
                                          repair_attempts=2)
        self.assertTrue(all(p.rationale == "original" for p in plans))
        self.assertTrue(all(e.budget_valid for e in evaluations))
        self.assertEqual(len(a.repairs), 2)
        self.assertTrue(all(c["repair_attempts"] == 2 for c in self.checkpoint()["cases"].values()))

    def test_initial_pass_skips_repair(self):
        a = Campaign()
        run_pipeline(self.requests, a, Evaluator(True), self.directory, repair_attempts=2)
        self.assertEqual(a.repairs, [])

    def test_invalid_repair_keeps_original(self):
        plans, _ = run_pipeline(self.requests, Campaign("invalid"), Evaluator(),
                                self.directory, repair_attempts=1)
        self.assertTrue(all(p.rationale == "original" for p in plans))
        self.assertTrue(all(c["repair_attempts"] == 1 for c in self.checkpoint()["cases"].values()))

    def test_interrupt_after_initial_checkpoint(self):
        with self.assertRaises(RuntimeError):
            run_pipeline(self.requests, Campaign("interrupt"), Evaluator(), self.directory,
                         repair_attempts=1)
        a = Campaign()
        _, evaluations = run_pipeline(self.requests, a, Evaluator(), self.directory,
                                      repair_attempts=1)
        self.assertEqual(a.calls, [])
        self.assertTrue(all(e.verdict == "pass" for e in evaluations))

    def test_split_invalid_initial_batch(self):
        a = Campaign("split")
        run_pipeline(self.requests, a, Evaluator(True), self.directory, repair_attempts=1)
        self.assertEqual(list(map(len, a.calls)), [2, 1, 1])

    def test_rank_never_trades_valid_flags(self):
        a = result("test", "fail", .2)
        b = result("test", "pass", 1, False)
        self.assertFalse(improved(a, b))


if __name__ == "__main__":
    unittest.main()
