
import os
import sys
import json
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1]),
)

from config import DATASET_DIR
from infrastructure.llm_client import LLMClient
from infrastructure.usage_tracker import UsageTracker
from tools.creative_inspector import CreativeInspector


def test_tool_calling(client, model):

    print("\nTesting native tool calling...")

    tools = [
        {
            "type": "function",
            "function": {
                "name": "calculate_cost_per_outcome",
                "description": (
                    "Calculate advertising spend "
                    "per confirmed outcome."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "spend": {
                            "type": "number"
                        },
                        "outcomes": {
                            "type": "integer"
                        },
                    },
                    "required": [
                        "spend",
                        "outcomes",
                    ],
                },
            },
        }
    ]

    result = client.complete(
        case_id="smoke_tools",
        agent="capability_test",
        model=model,
        messages=[
            {
                "role": "user",
                "content": (
                    "Call calculate_cost_per_outcome "
                    "with spend 120 and outcomes 20. "
                    "You must use the supplied tool."
                ),
            }
        ],
        tools=tools,
    )

    calls = result["tool_calls"]

    assert calls, "No tool calls returned"

    call = calls[0]["function"]

    assert call["name"] == (
        "calculate_cost_per_outcome"
    )

    arguments = json.loads(
        call["arguments"]
    )

    assert arguments["spend"] == 120
    assert arguments["outcomes"] == 20

    print("Tool calling PASSED")
    print(arguments)


def test_vision(client, model):

    print("\nTesting image understanding...")

    inspector = CreativeInspector()

    images = sorted(
        path
        for path in (DATASET_DIR / "media").rglob("*")
        if path.suffix.lower()
        in inspector.IMAGE_EXTENSIONS
    )

    assert images, "No dataset images found"

    image = images[0]

    frame = inspector.inspect_image(image)

    message = client.image_message(
        (
            "Inspect this advertisement image. "
            "Return a JSON object with the keys "
            "description, visible_text, "
            "main_subject and call_to_action. "
            "Use null when information is not visible. "
            "Do not invent details."
        ),
        [frame],
    )

    result = client.complete_json(
        case_id="smoke_vision",
        agent="capability_test",
        model=model,
        messages=[message],
    )

    assert isinstance(result, dict)
    assert result.get("description")

    print("Vision PASSED")
    print("Image:", image.name)

    print(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False,
        )
    )


def main():

    tracker = UsageTracker()

    client = LLMClient(
        usage_tracker=tracker
    )

    campaign_model = os.getenv(
        "CAMPAIGN_MODEL"
    )

    vision_model = os.getenv(
        "VISION_MODEL"
    )

    test_tool_calling(
        client,
        campaign_model,
    )

    test_vision(
        client,
        vision_model,
    )

    print("\nAll capability tests passed")

    print("\nUsage summary:")

    print(
        json.dumps(
            tracker.summary(2),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
