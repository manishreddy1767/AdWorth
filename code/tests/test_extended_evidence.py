
import sys
from pathlib import Path

import pytest

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1]),
)

from config import (
    REQUESTS_FILE,
    SAMPLE_REQUESTS_FILE,
)

from schemas.request import load_requests
from tools.evidence_retriever import EvidenceRetriever


@pytest.fixture(scope="module")
def sample_bundles():

    retriever = EvidenceRetriever()

    return [
        retriever.retrieve(request)
        for request in load_requests(
            SAMPLE_REQUESTS_FILE
        )
    ]


def test_peer_delivery_isolation(sample_bundles):

    for bundle in sample_bundles:

        campaign_ids = {
            ad["ad_id"]
            for ad in bundle.ads
        }

        peer_ids = {
            ad["ad_id"]
            for ad in bundle.peer_ads
        }

        assert all(
            delivery["ad_id"] in campaign_ids
            for delivery in bundle.deliveries
        )

        assert all(
            delivery["ad_id"] in peer_ids
            for delivery in bundle.peer_deliveries
        )


def test_extended_delivery_cutoff(sample_bundles):

    for bundle in sample_bundles:

        cutoff = bundle.request.as_of.isoformat()

        deliveries = (
            bundle.peer_deliveries
            + bundle.comparison_deliveries
        )

        assert all(
            delivery["delivery_date"] <= cutoff
            for delivery in deliveries
        )


def test_extended_report_cutoff(sample_bundles):

    for bundle in sample_bundles:

        cutoff = bundle.request.as_of.isoformat()

        reports = (
            bundle.peer_outcome_reports
            + bundle.peer_secondary_reports
            + bundle.comparison_outcome_reports
            + bundle.comparison_secondary_reports
            + bundle.ab_tests
        )

        assert all(
            report["reported_on"] <= cutoff
            for report in reports
        )


def test_comparison_delivery_references(sample_bundles):

    for bundle in sample_bundles:

        ids = {
            delivery["delivery_id"]
            for delivery in bundle.comparison_deliveries
        }

        assert all(
            row["delivery_id"] in ids
            for row in bundle.ab_tests
        )


def test_comparison_view_unique_deliveries(sample_bundles):

    for bundle in sample_bundles:

        view = bundle.comparison_view()

        ids = [
            delivery["delivery_id"]
            for delivery in view.deliveries
        ]

        assert len(ids) == len(set(ids))


def test_comparison_view_preserves_original(sample_bundles):

    for bundle in sample_bundles:

        before = bundle.model_dump(mode="json")

        bundle.comparison_view()

        after = bundle.model_dump(mode="json")

        assert before == after


def test_source_identifiers(sample_bundles):

    for bundle in sample_bundles:

        identifiers = bundle.source_ids()

        assert bundle.request.case_id in identifiers

        assert bundle.brief.filename in identifiers

        for report in bundle.outcome_reports:

            assert report["report_id"] in identifiers

        for comparison in bundle.ab_tests:

            assert comparison["comparison_id"] in identifiers


def test_extended_retrieval_all_scored_cases():

    retriever = EvidenceRetriever()

    requests = load_requests(
        REQUESTS_FILE
    )

    assert len(requests) == 500

    for request in requests:

        bundle = retriever.retrieve(request)

        cutoff = request.as_of.isoformat()

        assert bundle.request.case_id == request.case_id

        assert all(
            delivery["delivery_date"] <= cutoff
            for delivery in (
                bundle.deliveries
                + bundle.peer_deliveries
                + bundle.comparison_deliveries
            )
        )

        campaign_ids = {
            ad["ad_id"]
            for ad in bundle.ads
        }

        assert all(
            delivery["ad_id"] in campaign_ids
            for delivery in bundle.deliveries
        )
