"""Load secret-free judge profiles and resolve credentials only from the environment."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


class JudgeProfileSettings(BaseModel):
    """Provider-neutral settings required to call one OpenAI-compatible judge endpoint."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    enabled: bool
    adapter: Literal["openai-chat-completions"]
    model_id_env: str = Field(alias="modelIdEnv", min_length=1)
    model_id_default: str | None = Field(default=None, alias="modelIdDefault")
    extra_body: dict[str, Any] = Field(default_factory=dict, alias="extraBody")
    base_url_env: str | None = Field(default=None, alias="baseUrlEnv")
    base_url_default: str | None = Field(default=None, alias="baseUrlDefault")
    base_url_required: bool = Field(default=False, alias="baseUrlRequired")
    api_key_env: str = Field(alias="apiKeyEnv", min_length=1)
    api_mode: Literal["chat_completions"] = Field(alias="apiMode")
    structured_output: Literal["json_schema", "json_object", "prompt_only"] = Field(alias="structuredOutput")
    max_tokens_field: Literal["max_tokens", "max_completion_tokens"] = Field(alias="maxTokensField")
    temperature: float | None = Field(default=None, ge=0, le=2)
    timeout_seconds: float = Field(alias="timeoutSeconds", gt=0, le=600)
    max_retries: int = Field(alias="maxRetries", ge=0, le=5)
    max_concurrency: int = Field(alias="maxConcurrency", ge=1, le=4)
    max_output_tokens: int = Field(alias="maxOutputTokens", ge=64, le=8192)
    input_cost_per_million_usd: float | None = Field(default=None, alias="inputCostPerMillionUsd", ge=0)
    output_cost_per_million_usd: float | None = Field(default=None, alias="outputCostPerMillionUsd", ge=0)


class JudgeConfiguration(BaseModel):
    """Versioned profile map; selection is explicit and never silently falls back."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_version: int = Field(alias="schemaVersion", ge=1)
    default_profile: str | None = Field(alias="defaultProfile")
    eval_mode: Literal["llm"] = Field(alias="evalMode")
    profiles: dict[str, JudgeProfileSettings]

    def select(self, name: str | None = None) -> ResolvedJudgeProfile:
        """Resolve one profile and its environment-backed credentials for a run."""

        selected = name or self.default_profile
        if not selected or selected not in self.profiles:
            raise ValueError("Select a configured judge profile explicitly")
        settings = self.profiles[selected]
        if not settings.enabled:
            raise ValueError(f"Judge profile is disabled: {selected}")
        model_id = os.environ.get(settings.model_id_env, "").strip() or settings.model_id_default or ""
        api_key = os.environ.get(settings.api_key_env, "").strip()
        configured_url = os.environ.get(settings.base_url_env, "").strip() if settings.base_url_env else ""
        base_url = configured_url or settings.base_url_default or ""
        if not model_id:
            raise ValueError(f"Missing model identifier environment variable: {settings.model_id_env}")
        if not api_key:
            raise ValueError(f"Missing judge credential environment variable: {settings.api_key_env}")
        if settings.base_url_required and not base_url:
            raise ValueError(f"Missing judge endpoint environment variable: {settings.base_url_env}")
        return ResolvedJudgeProfile(
            name=selected,
            settings=settings,
            model_id=model_id,
            api_key=api_key,
            base_url=base_url or None,
        )


class ResolvedJudgeProfile(BaseModel):
    """In-memory resolved credentials; never serialize this object into run manifests."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    name: str
    settings: JudgeProfileSettings
    model_id: str
    api_key: str
    base_url: str | None

    def manifest(self) -> dict[str, object]:
        """Return non-secret settings only."""

        from urllib.parse import urlparse

        endpoint_host = urlparse(self.base_url).hostname if self.base_url else "api.openai.com"

        return {
            "profile": self.name,
            "adapter": self.settings.adapter,
            "modelId": self.model_id,
            "endpointHost": endpoint_host,
            "structuredOutput": self.settings.structured_output,
            "temperature": self.settings.temperature,
            "timeoutSeconds": self.settings.timeout_seconds,
            "maxRetries": self.settings.max_retries,
            "inputCostPerMillionUsd": self.settings.input_cost_per_million_usd,
            "outputCostPerMillionUsd": self.settings.output_cost_per_million_usd,
        }


def load_judge_configuration(path: Path) -> JudgeConfiguration:
    """Read and validate the safe YAML profile configuration."""

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Judge configuration must contain a YAML object")
    return JudgeConfiguration.model_validate(data)
