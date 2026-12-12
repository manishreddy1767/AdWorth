
import json
import os
from collections import defaultdict
from pathlib import Path
from threading import Lock


class UsageTracker:

    def __init__(self):

        self.lock = Lock()

        self.records = []

        self.pricing = json.loads(
            os.getenv("MODEL_PRICING_JSON", "{}")
        )

    def record(
        self,
        case_id,
        provider,
        model,
        input_tokens,
        output_tokens,
        agent,
    ):

        pricing = self.pricing.get(
            f"{provider}/{model}",
            self.pricing.get(model),
        )

        cost = None

        if (
            pricing is not None
            and input_tokens is not None
            and output_tokens is not None
        ):

            cost = (
                input_tokens
                * pricing["input_per_million"]
                + output_tokens
                * pricing["output_per_million"]
            ) / 1_000_000

        record = {
            "case_id": case_id,
            "provider": provider,
            "model": model,
            "agent": agent,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "estimated_cost_usd": cost,
        }

        with self.lock:
            self.records.append(record)

        return record

    def summary(self, request_count):

        with self.lock:
            records = list(self.records)

        models = defaultdict(
            lambda: {
                "calls": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "known_cost_usd": 0.0,
                "unpriced_calls": 0,
                "missing_usage_calls": 0,
            }
        )

        for record in records:

            key = (
                record["provider"]
                + "/"
                + record["model"]
            )

            item = models[key]

            item["calls"] += 1

            item["input_tokens"] += (
                record["input_tokens"] or 0
            )

            item["output_tokens"] += (
                record["output_tokens"] or 0
            )

            if (
                record["input_tokens"] is None
                or record["output_tokens"] is None
            ):
                item["missing_usage_calls"] += 1

            cost = record["estimated_cost_usd"]

            if cost is None:
                item["unpriced_calls"] += 1
            else:
                item["known_cost_usd"] += cost

        input_tokens = sum(
            item["input_tokens"]
            for item in models.values()
        )

        output_tokens = sum(
            item["output_tokens"]
            for item in models.values()
        )

        total_tokens = input_tokens + output_tokens

        known_cost = sum(
            item["known_cost_usd"]
            for item in models.values()
        )

        unpriced = sum(
            item["unpriced_calls"]
            for item in models.values()
        )

        missing_usage = sum(
            item["missing_usage_calls"]
            for item in models.values()
        )

        return {
            "requests": request_count,
            "model_calls": len(records),
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": total_tokens,
            "average_tokens_per_request": (
                total_tokens / request_count
                if request_count else 0
            ),
            "known_cost_usd": known_cost,
            "estimated_total_cost_usd": (
                known_cost if unpriced == 0 else None
            ),
            "estimated_cost_per_request_usd": (
                known_cost / request_count
                if request_count and unpriced == 0
                else None
            ),
            "unpriced_calls": unpriced,
            "missing_usage_calls": missing_usage,
            "models": dict(models),
        }

    def write_report(self, path, request_count):

        summary = self.summary(request_count)

        lines = [
            "# Token Usage and Cost Analysis",
            "",
            f"- Requests: {summary['requests']}",
            f"- Model calls: {summary['model_calls']}",
            f"- Input tokens: {summary['input_tokens']}",
            f"- Output tokens: {summary['output_tokens']}",
            f"- Total recorded tokens: {summary['total_tokens']}",
            "- Average recorded tokens per request: "
            f"{summary['average_tokens_per_request']:.2f}",
            "- Estimated total cost (USD): "
            f"{summary['estimated_total_cost_usd']}",
            "- Estimated cost per request (USD): "
            f"{summary['estimated_cost_per_request_usd']}",
            f"- Unpriced calls: {summary['unpriced_calls']}",
            "- Calls with missing token usage: "
            f"{summary['missing_usage_calls']}",
            "",
            "## Per-model breakdown",
            "",
            "| Model | Calls | Input | Output | Known cost USD | Unpriced calls |",
            "|---|---:|---:|---:|---:|---:|",
        ]

        for model, item in summary["models"].items():

            lines.append(
                f"| {model} "
                f"| {item['calls']} "
                f"| {item['input_tokens']} "
                f"| {item['output_tokens']} "
                f"| {item['known_cost_usd']:.6f} "
                f"| {item['unpriced_calls']} |"
            )

        lines.extend([
            "",
            "Costs are estimates based on configured model prices.",
            "Missing usage or pricing is not treated as zero cost.",
        ])

        path = Path(path)

        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        path.write_text(
            "\n".join(lines) + "\n",
            encoding="utf-8",
        )

        return summary
