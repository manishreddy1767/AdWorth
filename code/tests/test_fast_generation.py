import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agents.fast_campaign_agent import FastCampaignAgent


class Builder:
    def prepare(self, evidence, interpretation):
        return SimpleNamespace(plan=SimpleNamespace(case_id=evidence.request.case_id, rationale="baseline"))


class Client:
    def __init__(self, response):
        self.response = response
        self.calls = 0

    def complete_json(self, **kwargs):
        self.calls += 1
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


class FastGenerationTests(unittest.TestCase):
    def agent(self, response):
        agent = FastCampaignAgent.__new__(FastCampaignAgent)
        agent.llm = Client(response)
        agent.model = "fake"
        agent.max_frames = 0
        agent.builder = Builder()
        agent.retriever = SimpleNamespace(retrieve=lambda r: SimpleNamespace(
            request=r, summary=lambda: {}))
        agent.interpreter = SimpleNamespace(validate_interpretation=lambda i, e: i)
        agent.trace = lambda *args: None
        agent._payload = lambda e, b, c, n: ({"case_id": e.request.case_id,
                                                "creative_observations": []}, [])
        def finalize(evidence, interpretation, context, patch):
            context.plan.rationale += " " + patch.contextual_reasoning
            return context.plan
        agent.finalize = finalize
        return agent

    def requests(self):
        return [SimpleNamespace(case_id=i, objective="cost_per_outcome", success_event="confirmed")
                for i in ("a", "b", "c")]

    def test_single_call_and_per_case_fallback(self):
        agent = self.agent({"cases": [
            {"case_id": "a", "patch": {"contextual_reasoning": "valid enrichment"}},
            {"case_id": "b", "patch": {"restrictions": [{"bad": "data"}]}},
        ]})
        with patch.dict(os.environ, {"ADWORTH_FAST_GENERATION": "1"}):
            plans = agent.run_batch(self.requests())
        self.assertEqual(agent.llm.calls, 1)
        self.assertEqual([p.case_id for p in plans], ["a", "b", "c"])
        self.assertIn("valid enrichment", plans[0].rationale)
        self.assertIn("not verified", plans[1].rationale)
        self.assertIn("not verified", plans[2].rationale)
        self.assertEqual(set(agent.last_batch), {"a", "b", "c"})

    def test_local_mode(self):
        agent = self.agent(RuntimeError("API must not be called"))
        with patch.dict(os.environ, {"ADWORTH_FAST_GENERATION": "local"}):
            plans = agent.run_batch(self.requests())
        self.assertEqual(agent.llm.calls, 0)
        self.assertEqual(len(plans), 3)

    def test_malformed_response(self):
        agent = self.agent(ValueError("malformed JSON"))
        with patch.dict(os.environ, {"ADWORTH_FAST_GENERATION": "1"}):
            plans = agent.run_batch(self.requests())
        self.assertEqual(agent.llm.calls, 1)
        self.assertEqual(len(plans), 3)

    def test_api_failure_propagates(self):
        agent = self.agent(RuntimeError("API failure"))
        with patch.dict(os.environ, {"ADWORTH_FAST_GENERATION": "1"}):
            with self.assertRaises(RuntimeError):
                agent.run_batch(self.requests())

if __name__ == "__main__":
    unittest.main()
