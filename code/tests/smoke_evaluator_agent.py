import json
import sys
import tempfile

from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1]),
)

from config import SAMPLE_REQUESTS_FILE

from schemas.request import load_requests

from infrastructure.llm_client import LLMClient
from infrastructure.usage_tracker import UsageTracker
from infrastructure.trace_logger import TraceLogger

from agents.campaign_agent import CampaignAgent
from agents.evaluator_agent import EvaluatorAgent

from evaluation.report_writer import (
    EvaluationReportWriter,
)


def main():

    tracker = UsageTracker()

    with tempfile.TemporaryDirectory() as temporary:

        directory = Path(temporary)

        client = LLMClient(
            usage_tracker=tracker,

            trace_logger=TraceLogger(
                directory / "traces"
            ),
        )

        campaign_agent = CampaignAgent(
            llm_client=client
        )

        evaluator_agent = EvaluatorAgent(
            llm_client=client
        )

        requests = load_requests(
            SAMPLE_REQUESTS_FILE
        )[:2]

        print(
            "\nGenerating campaign plans..."
        )

        plans = campaign_agent.run_batch(
            requests
        )

        print(
            "\nEvaluating campaign plans..."
        )

        results = evaluator_agent.evaluate_batch(
            plans,

            campaign_agent.last_batch,
        )

        assert len(results) == len(requests)

        for result in results:

            print("\n" + "=" * 60)

            print("Case:", result.case_id)

            print(
                "Verdict:",
                result.verdict,
            )

            print(
                "Overall score:",
                result.overall_score,
            )

            print(
                json.dumps(
                    result.model_dump(
                        mode="json"
                    ),

                    indent=2,

                    ensure_ascii=False,
                )
            )

        report_path = (
            directory / "evaluation.md"
        )

        EvaluationReportWriter().write(
            results,

            report_path,

            expected_case_ids=[
                request.case_id

                for request in requests
            ],
        )

        assert report_path.exists()

        print(
            "\nEvaluation report generation passed."
        )

        print("\nUsage summary:")

        print(
            json.dumps(
                tracker.summary(
                    len(requests)
                ),

                indent=2,
            )
        )

        print(
            "\nLIVE EVALUATOR SMOKE TEST PASSED"
        )


if __name__ == "__main__":

    main()