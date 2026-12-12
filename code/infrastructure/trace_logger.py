
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from dataclasses import asdict, is_dataclass


class TraceLogger:

    SENSITIVE_KEYS = {
        "api_key",
        "llm_api_key",
        "google_api_key",
        "gemini_api_key",
        "x-goog-api-key",
        "authorization",
        "password",
        "secret",
        "access_token",
        "refresh_token",
    }

    def __init__(self, trace_dir):

        self.trace_dir = Path(trace_dir)

        self.trace_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.lock = Lock()

    def sanitize(self, value):

        if is_dataclass(value):
            return self.sanitize(asdict(value))

        if hasattr(value, "model_dump"):
            return self.sanitize(
                value.model_dump(mode="json")
            )

        if isinstance(value, dict):

            return {
                key: (
                    "[REDACTED]"
                    if str(key).lower() in self.SENSITIVE_KEYS
                    else self.sanitize(item)
                )
                for key, item in value.items()
            }

        if isinstance(value, (list, tuple)):
            return [
                self.sanitize(item)
                for item in value
            ]

        if isinstance(value, str):

            if value.startswith("data:image/"):
                return "[IMAGE DATA OMITTED]"

            value = re.sub(
                r"AIza[0-9A-Za-z_-]{35}",
                "[REDACTED_GOOGLE_API_KEY]",
                value,
            )

            value = re.sub(
                r"\bsk-[A-Za-z0-9_-]{12,}\b",
                "[REDACTED]",
                value,
            )

            value = re.sub(
                r"(?i)Bearer\s+[A-Za-z0-9._-]+",
                "Bearer [REDACTED]",
                value,
            )

            value = re.sub(
                r"\bgh[pousr]_[A-Za-z0-9]{30,}\b",
                "[REDACTED_GITHUB_TOKEN]",
                value,
            )

            return value

        return value

    def log(
        self,
        case_id,
        agent,
        event,
        data=None,
    ):

        if not re.fullmatch(
            r"[A-Za-z0-9_-]+",
            case_id,
        ):
            raise ValueError("Invalid case ID")

        record = {
            "timestamp": datetime.now(
                timezone.utc
            ).isoformat(),
            "case_id": case_id,
            "agent": agent,
            "event": event,
            "data": self.sanitize(data),
        }

        path = self.trace_dir / f"{case_id}.jsonl"

        with self.lock:

            with path.open(
                "a",
                encoding="utf-8",
            ) as file:

                file.write(
                    json.dumps(
                        record,
                        ensure_ascii=False,
                        default=str,
                    )
                    + "\n"
                )

        return record
