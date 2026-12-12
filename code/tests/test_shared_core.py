
from pathlib import Path
import sys

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1]),
)

from config import DATASET_DIR
from schemas.request import load_requests
from tools.sqlite_reader import SQLiteReader
from tools.brief_reader import BriefReader
from tools.evidence_retriever import EvidenceRetriever


def test_request_counts():
    requests = load_requests(
        DATASET_DIR / "marketing_requests.csv"
    )

    samples = load_requests(
        DATASET_DIR / "sample_marketing_requests.csv"
    )

    assert len(requests) == 500
    assert len(samples) == 37


def test_database_integrity():
    reader = SQLiteReader()

    databases = [
        "ads.sqlite",
        "case_scopes.sqlite",
        "delivery_report.sqlite",
        "outcome_reports.sqlite",
        "secondary_reports.sqlite",
        "ad_limits.sqlite",
        "ab_tests.sqlite",
        "video_segment_metrics.sqlite",
    ]

    for database in databases:
        assert reader.integrity_check(database), database


def test_campaign_briefs():
    reader = BriefReader()
    assert reader.count() == 30


def test_sample_retrieval():
    requests = load_requests(
        DATASET_DIR / "sample_marketing_requests.csv"
    )

    retriever = EvidenceRetriever()

    for request in requests:
        evidence = retriever.retrieve(request)

        assert evidence.brief.campaign_id == request.campaign_id
        assert evidence.ads
        assert evidence.scopes
        assert evidence.deliveries


def test_no_future_data():
    requests = load_requests(
        DATASET_DIR / "sample_marketing_requests.csv"
    )

    retriever = EvidenceRetriever()

    for request in requests:
        evidence = retriever.retrieve(request)
        cutoff = request.as_of.isoformat()

        for delivery in evidence.deliveries:
            assert delivery["delivery_date"] <= cutoff

        for reports in [
            evidence.outcome_reports,
            evidence.secondary_reports,
            evidence.ab_tests,
            evidence.video_segments,
            evidence.ad_limits,
        ]:
            for report in reports:
                assert report["reported_on"] <= cutoff

        for limit in evidence.ad_limits:
            assert limit["effective_on"] <= cutoff


def test_first_sample_evidence():
    requests = load_requests(
        DATASET_DIR / "sample_marketing_requests.csv"
    )

    request = next(
        item for item in requests
        if item.case_id == "case_01"
    )

    evidence = EvidenceRetriever().retrieve(request)

    assert any(
        item["comparison_id"] == "ab-test_01"
        for item in evidence.ab_tests
    )

    assert any(
        item["limit_id"] == "ad-limit_01"
        for item in evidence.ad_limits
    )

    assert any(
        item["segment_report_id"] == "video-segment_02"
        for item in evidence.video_segments
    )
