
from pathlib import Path
import sys
import json

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1]),
)

import pytest

from infrastructure.usage_tracker import UsageTracker
from infrastructure.trace_logger import TraceLogger
from infrastructure.llm_client import LLMClient
from infrastructure.csv_writer import CSVWriter
from schemas.campaign_plan import CampaignPlan


def test_usage_tracking():

    tracker = UsageTracker()

    tracker.pricing = {
        "test-model": {
            "input_per_million": 1,
            "output_per_million": 2,
        }
    }

    tracker.record(
        case_id="case_01",
        provider="test",
        model="test-model",
        input_tokens=1000,
        output_tokens=500,
        agent="campaign",
    )

    summary = tracker.summary(1)

    assert summary["model_calls"] == 1
    assert summary["total_tokens"] == 1500

    assert summary[
        "estimated_total_cost_usd"
    ] == pytest.approx(0.002)


def test_unknown_pricing():

    tracker = UsageTracker()

    tracker.pricing = {}

    tracker.record(
        "case_01",
        "test",
        "unknown-model",
        100,
        50,
        "campaign",
    )

    summary = tracker.summary(1)

    assert summary["unpriced_calls"] == 1
    assert summary["estimated_total_cost_usd"] is None


def test_usage_report(tmp_path):

    tracker = UsageTracker()

    path = tmp_path / "usage_report.md"

    tracker.write_report(path, 500)

    assert path.exists()

    assert "Token Usage" in path.read_text(
        encoding="utf-8"
    )


def test_trace_creation(tmp_path):

    logger = TraceLogger(tmp_path)

    logger.log(
        "case_01",
        "campaign",
        "evidence_retrieved",
        {"records": 10},
    )

    path = tmp_path / "case_01.jsonl"

    record = json.loads(
        path.read_text(encoding="utf-8")
    )

    assert record["case_id"] == "case_01"
    assert record["data"]["records"] == 10


def test_trace_redaction(tmp_path):

    logger = TraceLogger(tmp_path)

    record = logger.log(
        "case_01",
        "campaign",
        "test",
        {
            "api_key": "secret-value",
            "image": "data:image/jpeg;base64,ABC",
        },
    )

    assert record["data"]["api_key"] == "[REDACTED]"

    assert record["data"]["image"] == (
        "[IMAGE DATA OMITTED]"
    )


def test_json_parsing():

    assert LLMClient.parse_json(
        '{"result": 42}'
    ) == {"result": 42}

    assert LLMClient.parse_json(
        '```json\n{"result": 42}\n```'
    ) == {"result": 42}


def test_csv_writer(tmp_path):

    plan = CampaignPlan(
        case_id="case_01",
        unallocated_budget_usd=100,
        rationale="Insufficient evidence",
    )

    path = tmp_path / "output.csv"

    writer = CSVWriter()

    writer.write(
        [plan],
        path,
        expected_case_ids=["case_01"],
    )

    result = writer.validate(path)

    assert result["valid"]
    assert result["rows"] == 1
    assert result["columns"] == 8


def test_duplicate_cases_rejected(tmp_path):

    plan = CampaignPlan(
        case_id="case_01",
        unallocated_budget_usd=100,
        rationale="Insufficient evidence",
    )

    with pytest.raises(ValueError):

        CSVWriter().write(
            [plan, plan],
            tmp_path / "output.csv",
        )


def test_missing_cases_rejected(tmp_path):

    with pytest.raises(ValueError):

        CSVWriter().write(
            [],
            tmp_path / "output.csv",
            expected_case_ids=["case_01"],
        )
