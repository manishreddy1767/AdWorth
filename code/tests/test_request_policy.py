import csv
import json
import sys
import unittest
from datetime import date
from decimal import Decimal, ROUND_DOWN
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import REQUESTS_FILE, SAMPLE_REQUESTS_FILE, SAMPLE_OUTPUT_FILE
from schemas.request import load_requests
from schemas.interpretation import RequestInterpretation
from planning.plan_builder import PlanBuilder
from planning.request_policy import (
    parse_request_policy, allocation_violations, resolve_financial_interpretation,
)
from tools.evidence_retriever import EvidenceRetriever
from tools.financial_resolver import FinancialResolver


class RequestPolicyTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.retriever = EvidenceRetriever()
        cls.builder = PlanBuilder()

    def baseline(self, request):
        evidence = self.retriever.retrieve(request)
        interpretation = RequestInterpretation(
            case_id=request.case_id,
            objective_description=request.objective,
            qualifying_outcome=request.success_event,
        )
        return evidence, interpretation, self.builder.prepare(evidence, interpretation)

    def test_future_cap_excluded(self):
        q = SimpleNamespace(
            case_id="synthetic",
            as_of=date(2026, 4, 2),
            budget_usd=100,
            question=(
                "The shared cap covers ad_1 and ad_2 together. "
                "The shared cap published and effective on 2026-04-01 was $70. "
                "The shared cap published and effective on 2026-04-03 is $95."
            ),
        )
        cap, = parse_request_policy(q).shared_caps
        self.assertEqual(cap.max_spend_usd, 70)
        self.assertEqual(set(cap.ad_ids), {"ad_1", "ad_2"})

    def test_sample_allocations(self):
        with open(SAMPLE_OUTPUT_FILE, encoding="utf-8-sig") as file:
            expected = {r["case_id"]: r for r in csv.DictReader(file)}
        for q in load_requests(SAMPLE_REQUESTS_FILE):
            with self.subTest(case=q.case_id):
                _, _, context = self.baseline(q)
                plan = context.plan
                got = {(a.ad_variant_id, a.scope.scope_id): a.allocation_usd
                       for a in plan.allocations}
                want = {(a["ad_variant_id"], a["scope"]["scope_id"]): a["allocation_usd"]
                        for a in json.loads(expected[q.case_id]["allocations_json"])}
                self.assertEqual(got, want)
                self.assertAlmostEqual(plan.unallocated_budget_usd,
                                       float(expected[q.case_id]["unallocated_budget_usd"]))

    def test_scored_explicit_constraints(self):
        resolver = FinancialResolver()
        for q in load_requests(REQUESTS_FILE):
            with self.subTest(case=q.case_id):
                evidence, interpretation, context = self.baseline(q)
                plan = context.plan
                policy = parse_request_policy(q)
                self.assertFalse(allocation_violations(q, plan.allocations))
                self.assertAlmostEqual(
                    sum(a.allocation_usd for a in plan.allocations)
                    + plan.unallocated_budget_usd,
                    q.budget_usd,
                )
                metrics = {(m.ad_id, m.scope_id): m for m in context.metrics}
                for a in plan.allocations:
                    m = metrics[a.ad_variant_id, a.scope.scope_id]
                    self.assertGreaterEqual(
                        m.confirmed_outcomes or 0,
                        policy.minimum_confirmed_outcomes,
                    )
                if policy.full_budget_reservation:
                    financial = resolve_financial_interpretation(
                        evidence, interpretation
                    ).financial_mapping()
                    forecasts = context.optimization.reservation_forecasts
                    self.assertGreaterEqual(len(forecasts), 2)
                    for row in forecasts:
                        m = metrics[row["ad_id"], row["scope_id"]]
                        whole = int((Decimal(str(q.budget_usd))
                                     * Decimal(str(m.confirmed_outcomes))
                                     / Decimal(str(m.spend_usd))).to_integral_value(rounding=ROUND_DOWN))
                        self.assertEqual(row["outcomes"], whole)
                        terms = resolver.resolve(q, financial, m.ad_id, m.scope_id)
                        net = whole * (terms["outcome_value_usd"] - terms["incentive_cost_usd"]) - q.budget_usd
                        self.assertAlmostEqual(row["net_value"], round(net, 2))
                    if plan.allocations:
                        self.assertEqual(len(plan.allocations), 1)
                        self.assertEqual(plan.allocations[0].allocation_usd, q.budget_usd)
                        self.assertGreater(context.optimization.projected_net_value, 0)


if __name__ == "__main__":
    unittest.main()
