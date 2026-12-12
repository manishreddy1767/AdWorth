import sys
import os
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1]),
)

from config import ROOT_DIR
from infrastructure.llm_client import LLMClient
from infrastructure.usage_tracker import UsageTracker


def main():

    tracker = UsageTracker()

    client = LLMClient(
        usage_tracker=tracker
    )

    models = list(dict.fromkeys([
        os.getenv("CAMPAIGN_MODEL"),
        os.getenv("EVALUATION_MODEL"),
        os.getenv("VISION_MODEL"),
    ]))

    for model in models:

        print(f"\nTesting model: {model}")

        try:

            response = client.complete_json(
                case_id="smoke_test",
                agent="connectivity_test",
                model=model,
                messages=[
                    {
                        "role": "user",
                        "content": (
                            'Return a JSON object containing '
                            '"status": "connected" and '
                            '"result": 42. Return only JSON.'
                        ),
                    }
                ],
            )

            assert response["status"] == "connected"
            assert response["result"] == 42

            print("PASSED:", response)

        except Exception as error:

            print(
                "FAILED:",
                type(error).__name__,
                str(error),
            )

    print("\nUsage summary:")
    print(tracker.summary(1))


if __name__ == "__main__":
    main()