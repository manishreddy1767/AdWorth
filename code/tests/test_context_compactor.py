import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from infrastructure.context_compactor import (
    compact_payload, compact_json, pack_rows, unpack_rows, unpack_sources
)
from config import REQUESTS_FILE, SAMPLE_REQUESTS_FILE
from tools.evidence_retriever import EvidenceRetriever
from planning.plan_builder import PlanBuilder
from schemas.request import load_requests


class ContextCompactorTests(unittest.TestCase):
    def test_roundtrip_all_cases(self):
        retriever = EvidenceRetriever()
        builder = PlanBuilder()
        before = after = 0
        for request in load_requests(SAMPLE_REQUESTS_FILE) + load_requests(REQUESTS_FILE):
            with self.subTest(case=request.case_id):
                evidence = retriever.retrieve(request)
                sources = builder.build_source_index(evidence)
                measurements = [
                    {"report_id": r["report_id"], "delivery_id": r["delivery_id"],
                     "event": r["event"], "definition": r.get("measurement_definition"),
                     "reported_on": r["reported_on"], "settles_on": r.get("settles_on")}
                    for r in evidence.comparison_view().outcome_reports + evidence.peer_outcome_reports
                    if r["reported_on"] <= request.as_of.isoformat()
                ]
                raw = {"cases": [{"case_id": request.case_id, "source_index": sources,
                                  "measurement_definitions": measurements,
                                  "client_ads": evidence.ads, "peer_ads": evidence.peer_ads,
                                  "client_scopes": evidence.scopes, "peer_scopes": evidence.peer_scopes,
                                  "video_segments": evidence.video_segments}]}
                original = compact_json(raw)
                with patch.dict(os.environ, {"ADWORTH_COMPACT_CONTEXT": "1"}):
                    packed = compact_payload(raw)
                result = packed["cases"][0]
                self.assertEqual(unpack_sources(result["source_index"]), sources)
                for key in raw["cases"][0]:
                    if key not in {"case_id", "source_index"}:
                        self.assertEqual(unpack_rows(result[key]), raw["cases"][0][key])
                self.assertEqual(compact_json(raw), original)
                before += len(original)
                after += len(compact_json(packed))
        self.assertLess(after, before)
        print(f"Selected evidence characters: {before} -> {after} ({1-after/before:.1%} reduction)")

    def test_null_zero_boolean_and_order(self):
        rows = [{"report_id": str(i), "event": "same event", "definition": "definition " * 30,
                 "count": [None, 0, False, 2][i % 4]} for i in range(30)]
        packed = pack_rows(rows)
        self.assertIsInstance(packed, dict)
        # JSON comparison also distinguishes False from 0.
        self.assertEqual(json.dumps(unpack_rows(packed), sort_keys=True),
                         json.dumps(rows, sort_keys=True))

    def test_disable(self):
        p = {"cases": [{"source_index": {"x": "sample"}}]}
        with patch.dict(os.environ, {"ADWORTH_COMPACT_CONTEXT": "0"}):
            self.assertIs(compact_payload(p), p)

if __name__ == "__main__":
    unittest.main()
