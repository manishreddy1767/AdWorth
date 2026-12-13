import json
import os
import time

from urllib.parse import urlparse

from openai import (
    OpenAI,
    APIConnectionError,
    APITimeoutError,
    RateLimitError,
    InternalServerError,
)

from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential_jitter,
    retry_if_exception_type,
)

from config import ROOT_DIR, MAX_RETRIES
from infrastructure.usage_tracker import UsageTracker


class LLMClient:

    def __init__(
        self,
        usage_tracker=None,
        trace_logger=None,
    ):

        self.base_url = os.getenv(
            "LLM_BASE_URL",
            "https://api.openai.com/v1",
        )

        self.api_key = os.getenv(
            "LLM_API_KEY",
            "",
        )

        if not self.api_key:
            raise ValueError(
                "LLM_API_KEY is not configured"
            )

        self.provider = (
            urlparse(self.base_url).hostname
            or "unknown"
        )

        self.usage_tracker = (
            usage_tracker
            if usage_tracker is not None
            else UsageTracker()
        )

        self.trace_logger = trace_logger

        self.min_request_interval = max(
            0.0,
            float(
                os.getenv(
                    "LLM_MIN_REQUEST_INTERVAL_SECONDS",
                    "0",
                )
            ),
        )

        self.last_request_started = None

        self.client = OpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            timeout=float(
                os.getenv(
                    "LLM_TIMEOUT_SECONDS",
                    "120",
                )
            ),
            max_retries=0,
        )

    @retry(
        stop=stop_after_attempt(
            MAX_RETRIES
        ),

        wait=wait_exponential_jitter(
            initial=10,
            max=90,
            jitter=5,
        ),

        retry=retry_if_exception_type((
            APIConnectionError,
            APITimeoutError,
            RateLimitError,
            InternalServerError,
        )),

        reraise=True,
    )
    def _request(self, payload):

        if self.last_request_started is not None:

            elapsed = (
                time.monotonic()
                - self.last_request_started
            )

            remaining = (
                self.min_request_interval
                - elapsed
            )

            if remaining > 0:

                time.sleep(remaining)

        self.last_request_started = time.monotonic()

        return self.client.chat.completions.create(
            **payload
        )

    def complete(
        self,
        case_id,
        agent,
        model,
        messages,
        tools=None,
        json_mode=False,
        max_tokens=None,
    ):

        if not model:

            raise ValueError(
                "Model name is missing"
            )

        payload = {
            "model": model,
            "messages": messages,
        }

        if tools:

            payload["tools"] = tools

        if json_mode:

            payload["response_format"] = {
                "type": "json_object"
            }

        if max_tokens is not None:

            payload["max_completion_tokens"] = (
                max_tokens
            )

        if self.trace_logger:

            self.trace_logger.log(
                case_id,
                agent,
                "llm_request",
                payload,
            )

        try:

            response = self._request(payload)

        except Exception as error:

            if self.trace_logger:

                self.trace_logger.log(
                    case_id,
                    agent,
                    "llm_error",
                    {
                        "model": model,

                        "error_type": (
                            type(error).__name__
                        ),
                    },
                )

            raise

        usage = response.usage

        self.usage_tracker.record(
            case_id=case_id,

            provider=self.provider,

            model=response.model or model,

            input_tokens=(
                usage.prompt_tokens
                if usage else None
            ),

            output_tokens=(
                usage.completion_tokens
                if usage else None
            ),

            agent=agent,
        )

        message = response.choices[0].message

        result = {
            "content": message.content,

            "tool_calls": [
                call.model_dump(mode="json")

                for call in (
                    message.tool_calls or []
                )
            ],

            "finish_reason": (
                response.choices[0].finish_reason
            ),
        }

        if self.trace_logger:

            self.trace_logger.log(
                case_id,
                agent,
                "llm_response",
                {
                    "model": response.model,

                    "result": result,

                    "usage": (
                        usage.model_dump()
                        if usage else None
                    ),
                },
            )

        return result

    @staticmethod
    def parse_json(content):

        if not content:

            raise ValueError(
                "Empty model response"
            )

        content = content.strip()

        if content.startswith("```"):

            lines = content.splitlines()

            if lines[-1].strip() == "```":

                content = "\n".join(
                    lines[1:-1]
                )

        return json.loads(content)

    def complete_json(
        self,
        case_id,
        agent,
        model,
        messages,
        schema=None,
        max_tokens=None,
    ):

        result = self.complete(
            case_id=case_id,

            agent=agent,

            model=model,

            messages=messages,

            json_mode=True,

            max_tokens=max_tokens,
        )

        data = self.parse_json(
            result["content"]
        )

        if schema is not None:

            return schema.model_validate(
                data
            )

        return data

    @staticmethod
    def image_message(text, frames):

        content = [
            {
                "type": "text",
                "text": text,
            }
        ]

        for frame in frames:

            if frame.timestamp_ms is not None:

                content.append({
                    "type": "text",

                    "text": (
                        "Original video timestamp: "
                        f"{frame.timestamp_ms} ms"
                    ),
                })

            content.append({
                "type": "image_url",

                "image_url": {
                    "url": frame.image_data_url,
                },
            })

        return {
            "role": "user",
            "content": content,
        }