
import sys
import json
import tempfile
from pathlib import Path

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
from tools.request_interpreter import RequestInterpreter
from tools.visual_analyzer import VisualAnalyzer

from infrastructure.llm_client import LLMClient
from infrastructure.usage_tracker import UsageTracker
from infrastructure.creative_cache import CreativeCache


def display(data):

    print(
        json.dumps(
            data,
            indent=2,
            ensure_ascii=False,
            default=str,
        )
    )


def test_request_interpretation(
    retriever,
    interpreter,
):

    print("\n" + "=" * 60)
    print("TEST 1: LIVE BATCH REQUEST INTERPRETATION")
    print("=" * 60)

    samples = load_requests(
        SAMPLE_REQUESTS_FILE
    )

    scored = load_requests(
        REQUESTS_FILE
    )

    financial_request = next(
        request
        for request in scored
        if request.case_id == "case_36"
    )

    requests = [
        samples[0],
        financial_request,
    ]

    bundles = [
        retriever.retrieve(request)
        for request in requests
    ]

    interpretations = (
        interpreter.interpret_batch(bundles)
    )

    assert len(interpretations) == 2

    for request, interpretation in zip(
        requests,
        interpretations,
    ):

        assert (
            interpretation.case_id
            == request.case_id
        )

        print("\nCase:", request.case_id)
        print("Objective:", request.objective)
        print("Original question:")
        print(request.question)

        print("\nInterpretation:")

        display(
            interpretation.model_dump(
                mode="json"
            )
        )

    financial_mapping = (
        interpretations[1].financial_mapping()
    )

    print("\nExtracted financial mapping:")

    for key, value in financial_mapping.items():

        print(key)
        display(value)

    print("\nBatch interpretation PASSED")

    return interpretations


def find_media_asset(
    retriever,
    analyzer,
    media_type,
):

    requests = load_requests(
        SAMPLE_REQUESTS_FILE
    )

    for request in requests:

        evidence = retriever.retrieve(
            request
        )

        for ad in evidence.ads:

            asset = analyzer.inspector.inspect(
                evidence,
                ad["ad_id"],
                include_frames=False,
            )

            if asset.media_type == media_type:

                return evidence, ad["ad_id"]

    raise RuntimeError(
        f"No {media_type} asset found"
    )


def test_visual_analysis(
    retriever,
    analyzer,
    tracker,
    media_type,
):

    print("\n" + "=" * 60)
    print(f"LIVE {media_type.upper()} ANALYSIS")
    print("=" * 60)

    evidence, ad_id = find_media_asset(
        retriever,
        analyzer,
        media_type,
    )

    print("Case:", evidence.request.case_id)
    print("Advertisement:", ad_id)

    before = tracker.summary(0)["model_calls"]

    first = analyzer.analyze(
        evidence,
        ad_id,
    )

    after_first = tracker.summary(0)["model_calls"]

    assert first["visual_analysis"] is not None

    assert (
        first["visual_analysis"]["media_type"]
        == media_type
    )

    assert first["cache_hit"] is False

    assert after_first == before + 1

    print("\nVisual analysis:")

    display(
        first["visual_analysis"]
    )

    # Reopen the cache to verify disk persistence.

    reopened_cache = CreativeCache(
        analyzer.cache.cache_dir
    )

    reopened_analyzer = VisualAnalyzer(
        llm_client=analyzer.llm,
        cache=reopened_cache,
        inspector=analyzer.inspector,
        model=analyzer.model,
    )

    second = reopened_analyzer.analyze(
        evidence,
        ad_id,
    )

    after_second = tracker.summary(0)["model_calls"]

    assert second["cache_hit"] is True

    assert (
        first["visual_analysis"]
        == second["visual_analysis"]
    )

    assert after_second == after_first

    print("\nInitial analysis: PASSED")
    print("Persistent cache reuse: PASSED")
    print("Additional API calls on cache hit: 0")

    return first


def main():

    tracker = UsageTracker()

    client = LLMClient(
        usage_tracker=tracker
    )

    retriever = EvidenceRetriever()

    interpreter = RequestInterpreter(
        llm_client=client
    )

    test_request_interpretation(
        retriever,
        interpreter,
    )

    with tempfile.TemporaryDirectory() as directory:

        cache = CreativeCache(
            Path(directory) / "creative_cache"
        )

        analyzer = VisualAnalyzer(
            llm_client=client,
            cache=cache,
        )

        test_visual_analysis(
            retriever,
            analyzer,
            tracker,
            "image",
        )

        test_visual_analysis(
            retriever,
            analyzer,
            tracker,
            "video",
        )

        print("\nCached media assets:", cache.count())

    print("\n" + "=" * 60)
    print("INTEGRATION TESTS PASSED")
    print("=" * 60)

    print("\nUsage summary:")

    display(
        tracker.summary(4)
    )


if __name__ == "__main__":
    main()
