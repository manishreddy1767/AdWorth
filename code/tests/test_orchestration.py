import sys
from pathlib import Path
import unittest
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import run_pipeline, PersistentUsageTracker
from config import SAMPLE_REQUESTS_FILE
from schemas.request import load_requests
from schemas.campaign_plan import CampaignPlan
from schemas.evaluation_result import EvaluationResult

class FakeCampaign:
    def __init__(self, fail_second=False):
        self.calls = []
        self.fail_second = fail_second

    def run_batch(self, batch):
        self.calls.append([r.case_id for r in batch])
        if self.fail_second and len(self.calls) == 2:
            raise RuntimeError('simulated API failure')
        self.last_batch = {r.case_id: {} for r in batch}
        return [CampaignPlan(case_id=r.case_id, unallocated_budget_usd=r.budget_usd,
                             rationale='test plan') for r in batch]

class FakeEvaluator:
    def evaluate_batch(self, plans, contexts):
        return [EvaluationResult(case_id=p.case_id, verdict='pass',
                                 evidence_score=1, reasoning_score=1, decision_score=1,
                                 budget_valid=True, eligibility_valid=True,
                                 constraints_valid=True, citations_valid=True,
                                 summary='mock evaluation') for p in plans]

class OrchestrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def test_resume(self):
        requests = load_requests(SAMPLE_REQUESTS_FILE)[:3]
        with self.assertRaises(RuntimeError):
            run_pipeline(requests, FakeCampaign(True), FakeEvaluator(), self.directory, batch_size=2)
        agent = FakeCampaign()
        plans, results = run_pipeline(requests, agent, FakeEvaluator(), self.directory, batch_size=2)
        self.assertEqual(agent.calls, [[requests[2].case_id]])
        self.assertEqual([p.case_id for p in plans], [r.case_id for r in requests])
        self.assertEqual(len(results), 3)
        with self.assertRaisesRegex(ValueError, 'different requests'):
            run_pipeline(requests[:1], agent, FakeEvaluator(), self.directory)

    def test_usage_resume(self):
        path = self.directory / 'usage.json'
        tracker = PersistentUsageTracker(path)
        tracker.record('test', 'provider', 'model', 3, 2, 'agent')
        resumed = PersistentUsageTracker(path)
        self.assertEqual(resumed.summary(1)['total_tokens'], 5)
        resumed.record('test', 'provider', 'model', 4, 1, 'agent')
        self.assertEqual(PersistentUsageTracker(path).summary(1)['total_tokens'], 10)

    def test_bad_coverage(self):
        class BadEvaluator:
            def evaluate_batch(self, plans, contexts):
                return []
        requests = load_requests(SAMPLE_REQUESTS_FILE)[:2]
        with self.assertRaisesRegex(ValueError, 'case IDs'):
            run_pipeline(requests, FakeCampaign(), BadEvaluator(), self.directory)
        agent = FakeCampaign()
        run_pipeline(requests, agent, FakeEvaluator(), self.directory)
        self.assertEqual(len(agent.calls), 1)

if __name__ == '__main__':
    unittest.main()
