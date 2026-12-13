import sys
import json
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
from infrastructure.csv_writer import CSVWriter

from agents.campaign_agent import CampaignAgent


def main():

    tracker = UsageTracker()

    with tempfile.TemporaryDirectory() as directory:

        directory = Path(directory)

        trace_logger = TraceLogger(
            directory / "traces"
        )

        client = LLMClient(
            usage_tracker=tracker,

            trace_logger=trace_logger,
        )

        agent = CampaignAgent(
            llm_client=client
        )

        requests = load_requests(
            SAMPLE_REQUESTS_FILE
        )[:2]

        print(
            "\nRunning live campaign agent "
            "on two sample requests..."
        )

        plans = agent.run_batch(
            requests
        )

        for plan in plans:

            print("\n" + "=" * 70)

            print(
                json.dumps(
                    plan.model_dump(
                        mode="json"
                    ),

                    indent=2,

                    ensure_ascii=False,
                )
            )

            print("\nAllocated:", plan.total_allocated)

            print(
                "Unallocated:",
                plan.unallocated_budget_usd,
            )

            print(
                "Creative recommendations:",
                len(plan.creative_recommendations),
            )

            print(
                "Comparisons:",
                len(plan.comparisons),
            )

        output_path = directory / "sample_agent_output.csv"

        writer = CSVWriter()

        writer.write(
            plans,

            output_path,

            expected_case_ids=[
                request.case_id
                for request in requests
            ],
        )

        print(
            "\nCSV validation:",
            writer.validate(output_path),
        )

        print(
            "\nUsage summary:"
        )

        print(
            json.dumps(
                tracker.summary(
                    len(requests)
                ),

                indent=2,
            )
        )

        print(
            "\nLIVE CAMPAIGN AGENT SMOKE TEST PASSED"
        )


if __name__ == "__main__":

    main()