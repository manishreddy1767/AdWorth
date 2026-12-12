
from pathlib import Path
import sys

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1]),
)

import pytest

from config import DATASET_DIR
from schemas.request import load_requests
from tools.evidence_retriever import EvidenceRetriever
from tools.metrics_calculator import MetricsCalculator


@pytest.fixture(scope="module")
def sample_metrics():

    requests = load_requests(
        DATASET_DIR / "sample_marketing_requests.csv"
    )

    request = next(
        item for item in requests
        if item.case_id == "case_01"
    )

    evidence = EvidenceRetriever().retrieve(request)

    metrics = MetricsCalculator().calculate(evidence)

    return {
        (item.ad_id, item.scope_id): item
        for item in metrics
    }


def test_safe_division():
    calculator = MetricsCalculator()

    assert calculator.safe_divide(10, 2) == 5
    assert calculator.safe_divide(10, 0) is None
    assert calculator.safe_divide(None, 5) is None
    assert calculator.safe_divide(0, 10) == 0


def test_secondary_operators():
    calculator = MetricsCalculator()

    assert calculator.check_limit(4, "<=", 10) is True
    assert calculator.check_limit(12, "<=", 10) is False

    assert calculator.check_limit(95, ">=", 90) is True
    assert calculator.check_limit(80, ">=", 90) is False

    assert calculator.check_limit(10, "<=", 10) is True
    assert calculator.check_limit(90, ">=", 90) is True

    assert calculator.check_limit(None, "<=", 10) is None


def test_latest_visible_report():
    calculator = MetricsCalculator()

    reports = [
        {
            "delivery_id": "d1",
            "event": "order",
            "count": None,
            "reported_on": "2026-06-01",
        },
        {
            "delivery_id": "d1",
            "event": "order",
            "count": 5,
            "reported_on": "2026-06-03",
        },
        {
            "delivery_id": "d1",
            "event": "order",
            "count": 10,
            "reported_on": "2026-06-08",
        },
    ]

    latest = calculator.latest_reports(
        reports,
        ["delivery_id", "event"],
        "2026-06-05",
    )

    assert latest[("d1", "order")]["count"] == 5


def test_boston_video(sample_metrics):
    result = sample_metrics[("ad_13", "scope_110")]

    assert result.confirmed_outcomes == 12
    assert result.cost_per_outcome == pytest.approx(6)
    assert result.secondary_value == pytest.approx(12)
    assert result.secondary_meets_limit is False


def test_boston_text(sample_metrics):
    result = sample_metrics[("ad_12", "scope_110")]

    assert result.confirmed_outcomes == 8
    assert result.cost_per_outcome == pytest.approx(9)
    assert result.secondary_value == pytest.approx(4)
    assert result.secondary_meets_limit is True


def test_seattle_video(sample_metrics):
    result = sample_metrics[("ad_13", "scope_29")]

    assert result.confirmed_outcomes == 15
    assert result.cost_per_outcome == pytest.approx(6)
    assert result.secondary_value == pytest.approx(100 / 30)
    assert result.secondary_meets_limit is True


def test_seattle_pending(sample_metrics):
    result = sample_metrics[("ad_12", "scope_29")]

    assert result.cost_per_outcome == pytest.approx(10)
    assert result.secondary_value is None
    assert result.secondary_status == "pending"
    assert result.secondary_meets_limit is None


def test_all_requests_calculation():
    calculator = MetricsCalculator()
    retriever = EvidenceRetriever()

    requests = load_requests(
        DATASET_DIR / "marketing_requests.csv"
    )

    for request in requests:
        evidence = retriever.retrieve(request)
        results = calculator.calculate(evidence)

        for result in results:
            assert result.spend_usd >= 0

            if result.secondary_value is not None:
                assert 0 <= result.secondary_value <= 100

            if result.confirmed_outcomes is not None:
                assert result.confirmed_outcomes >= 0
