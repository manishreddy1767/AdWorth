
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
from tools.ab_test_analyzer import ABTestAnalyzer
from tools.creative_inspector import CreativeInspector


@pytest.fixture(scope="module")
def evidence():

    requests = load_requests(
        DATASET_DIR / "sample_marketing_requests.csv"
    )

    request = next(
        item for item in requests
        if item.case_id == "case_01"
    )

    return EvidenceRetriever().retrieve(request)


def test_ab_comparison_exists(evidence):

    results = ABTestAnalyzer().analyze(evidence)

    comparison = next(
        item for item in results
        if item.comparison_id == "ab-test_01"
    )

    assert len(comparison.arms) == 2
    assert comparison.changed_elements
    assert comparison.held_fixed


def test_ab_arm_metrics(evidence):

    results = ABTestAnalyzer().analyze(evidence)

    comparison = next(
        item for item in results
        if item.comparison_id == "ab-test_01"
    )

    for arm in comparison.arms:

        assert arm.spend_usd > 0
        assert arm.confirmed_outcomes is not None
        assert arm.cost_per_outcome is not None
        assert arm.source_ids


def test_text_inspection(evidence):

    inspector = CreativeInspector()

    asset = inspector.inspect(
        evidence,
        "ad_12",
        include_frames=False,
    )

    assert asset.ad_id == "ad_12"
    assert asset.ad_copy
    assert asset.cta


def test_video_inspection(evidence):

    inspector = CreativeInspector()

    asset = inspector.inspect(
        evidence,
        "ad_13",
        include_frames=True,
    )

    assert asset.media_type == "video"
    assert asset.duration_ms > 0
    assert asset.frames
    assert len(asset.frames) <= 12

    for frame in asset.frames:

        assert frame.timestamp_ms >= 0
        assert frame.timestamp_ms < asset.duration_ms

        assert frame.image_data_url.startswith(
            "data:image/jpeg;base64,"
        )


def test_video_segment_evidence(evidence):

    inspector = CreativeInspector()

    segments = inspector.analyze_segments(
        evidence,
        "ad_13",
    )

    assert any(
        segment["segment_report_id"]
        == "video-segment_02"
        for segment in segments
    )

    for segment in segments:

        assert (
            segment["segment_start_ms"]
            < segment["segment_end_ms"]
        )

        assert (
            segment["reported_on"]
            <= evidence.request.as_of.isoformat()
        )


def test_media_path_safety():

    inspector = CreativeInspector()

    assert inspector.resolve_media(
        "../../outside.jpg"
    ) is None


def test_image_decoding():

    inspector = CreativeInspector()

    images = [
        path
        for path in (DATASET_DIR / "media").rglob("*")
        if path.suffix.lower()
        in inspector.IMAGE_EXTENSIONS
    ]

    assert images

    frame = inspector.inspect_image(images[0])

    assert frame.timestamp_ms is None

    assert frame.image_data_url.startswith(
        "data:image/jpeg;base64,"
    )


def test_all_sample_comparisons():

    requests = load_requests(
        DATASET_DIR / "sample_marketing_requests.csv"
    )

    retriever = EvidenceRetriever()
    analyzer = ABTestAnalyzer()

    for request in requests:

        bundle = retriever.retrieve(request)

        results = analyzer.analyze(bundle)

        for comparison in results:

            assert comparison.comparison_id

            arm_ids = [
                arm.arm_id
                for arm in comparison.arms
            ]

            assert len(arm_ids) == len(set(arm_ids))
