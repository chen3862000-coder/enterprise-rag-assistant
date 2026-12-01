"""OpenAI-compatible DeepEval judge adapter for selectable GPT/DeepSeek/Qwen profiles."""

from __future__ import annotations

import json
import re
from typing import Any

from deepeval.models import DeepEvalBaseLLM
from openai import AsyncOpenAI, OpenAI
from pydantic import BaseModel

from eval_runner.judge_config import ResolvedJudgeProfile


class JudgeBudgetExceeded(RuntimeError):
    """Stop a sequential judge run after its user-approved spend ceiling is reached."""


# DeepEval installs a tracing hook through its intentionally untyped subclass hook.
class OpenAICompatibleJudge(DeepEvalBaseLLM):  # type: ignore[no-untyped-call]
    """Call one configured chat-completions endpoint without logging prompts or outputs."""

    def __init__(self, profile: ResolvedJudgeProfile, maximum_cost_usd: float | None) -> None:
        self.profile = profile
        self.maximum_cost_usd = maximum_cost_usd
        options: dict[str, Any] = {
            "api_key": profile.api_key,
            "timeout": profile.settings.timeout_seconds,
            "max_retries": profile.settings.max_retries,
        }
        if profile.base_url:
            options["base_url"] = profile.base_url
        self._client = OpenAI(**options)
        self._async_client = AsyncOpenAI(**options)
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.cost_usd: float | None = 0.0
        super().__init__(model=profile.model_id)

    def load_model(self, *args: Any, **kwargs: Any) -> Any:
        """Return the configured synchronous client used by DeepEval's sync path."""

        return self._client

    def get_model_name(self) -> str:
        """Identify the exact configured judge model, excluding endpoint credentials."""

        return f"{self.profile.name}:{self.profile.model_id}"

    def generate(self, prompt: str, schema: type[BaseModel] | None = None, **_: Any) -> Any:
        """Generate text or a parsed metric schema using the selected endpoint mode."""

        completion = self._client.chat.completions.create(**self._request(prompt, schema))
        return self._result(completion, schema)

    async def a_generate(self, prompt: str, schema: type[BaseModel] | None = None, **_: Any) -> Any:
        """Asynchronous equivalent used by DeepEval's metric implementation."""

        completion = await self._async_client.chat.completions.create(**self._request(prompt, schema))
        return self._result(completion, schema)

    def supports_temperature(self) -> bool:
        """The selected chat-completions profile sends its configured temperature."""

        return self.profile.settings.temperature is not None

    def supports_structured_outputs(self) -> bool:
        """The adapter requests JSON mode or a JSON schema when the profile allows it."""

        return self.profile.settings.structured_output != "prompt_only"

    def _request(self, prompt: str, schema: type[BaseModel] | None) -> dict[str, Any]:
        messages = self._messages(prompt, schema)
        response_format = self._response_format(schema)
        request_size = len(messages[0]["content"].encode("utf-8"))
        if response_format is not None:
            request_size += len(json.dumps(response_format, separators=(",", ":")).encode("utf-8"))
        self._check_budget(request_size)
        request: dict[str, Any] = {
            "model": self.profile.model_id,
            "messages": messages,
            self.profile.settings.max_tokens_field: self.profile.settings.max_output_tokens,
        }
        if self.profile.settings.temperature is not None:
            request["temperature"] = self.profile.settings.temperature
        if response_format is not None:
            request["response_format"] = response_format
        if self.profile.settings.extra_body:
            request["extra_body"] = self.profile.settings.extra_body
        return request

    def _check_budget(self, request_size_bytes: int) -> None:
        """Use a conservative byte-based token upper bound before each paid request."""

        if self.maximum_cost_usd is None:
            return
        if self.cost_usd is None:
            raise JudgeBudgetExceeded(
                "Provider token usage unavailable; stopping to preserve the approved budget"
            )
        if self.cost_usd >= self.maximum_cost_usd:
            raise JudgeBudgetExceeded("Approved judge cost ceiling reached")
        input_rate = self.profile.settings.input_cost_per_million_usd
        output_rate = self.profile.settings.output_cost_per_million_usd
        if input_rate is None or output_rate is None:
            raise JudgeBudgetExceeded("Judge prices are not configured")
        request_upper_bound = (
            request_size_bytes * input_rate + self.profile.settings.max_output_tokens * output_rate
        ) / 1_000_000
        if self.cost_usd + request_upper_bound > self.maximum_cost_usd:
            raise JudgeBudgetExceeded("Next bounded request could exceed the approved judge cost ceiling")

    def _messages(self, prompt: str, schema: type[BaseModel] | None) -> list[dict[str, str]]:
        """Add schema instructions for providers configured for structured judge output."""

        if schema is None:
            return [{"role": "user", "content": prompt}]
        schema_json = json.dumps(schema.model_json_schema(), separators=(",", ":"))
        content = f"Return only valid JSON matching this schema.\nSchema: {schema_json}\n{prompt}"
        return [{"role": "user", "content": content}]

    def _response_format(self, schema: type[BaseModel] | None) -> dict[str, Any] | None:
        """Select the profile's advertised JSON response mode, without silent degradation."""

        if schema is None or self.profile.settings.structured_output == "prompt_only":
            return None
        if self.profile.settings.structured_output == "json_object":
            return {"type": "json_object"}
        return {
            "type": "json_schema",
            "json_schema": {
                "name": _schema_name(schema.__name__),
                "strict": True,
                "schema": schema.model_json_schema(),
            },
        }

    def _result(self, completion: Any, schema: type[BaseModel] | None) -> Any:
        choice = completion.choices[0] if completion.choices else None
        message = choice.message if choice else None
        content = message.content if message else None
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Judge provider returned an empty response")
        self._record_usage(getattr(completion, "usage", None))
        return schema.model_validate_json(content) if schema is not None else content.strip()

    def _record_usage(self, usage: Any) -> None:
        """Track provider-reported token usage and configured costs without retaining text."""

        if usage is None:
            self.cost_usd = None
            return
        prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion = int(getattr(usage, "completion_tokens", 0) or 0)
        self.prompt_tokens += prompt
        self.completion_tokens += completion
        input_rate = self.profile.settings.input_cost_per_million_usd
        output_rate = self.profile.settings.output_cost_per_million_usd
        if input_rate is None or output_rate is None or self.cost_usd is None:
            self.cost_usd = None
            return
        self.cost_usd += (prompt * input_rate + completion * output_rate) / 1_000_000


def _schema_name(name: str) -> str:
    """Normalize a Pydantic class name to the JSON-schema API's identifier shape."""

    return re.sub(r"[^a-zA-Z0-9_-]", "_", name)[:64] or "metric_result"
