from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import pytest
from pydantic import BaseModel, ValidationError

from faultgraph.domain.errors import LLMOutputError, LLMUnavailableError
from faultgraph.domain.settings import Settings
from faultgraph.providers.anthropic import AnthropicProvider
from faultgraph.providers.llm import Budget, Message

BUDGET = Budget(max_input_tokens=8192, max_output_tokens=300, timeout_seconds=20)
MESSAGES = (
    Message(role="system", content="Classify the question."),
    Message(role="user", content="Why is the queue growing?"),
)


class Verdict(BaseModel):
    intent: str


def response(**changes: Any) -> SimpleNamespace:
    fields: dict[str, Any] = {
        "stop_reason": "end_turn",
        "parsed_output": Verdict(intent="incident"),
        "usage": SimpleNamespace(
            input_tokens=120,
            output_tokens=9,
            cache_read_input_tokens=None,
            cache_creation_input_tokens=30,
        ),
    }
    return SimpleNamespace(**{**fields, **changes})


def provider_returning(result: Any) -> tuple[AnthropicProvider, dict[str, Any]]:
    provider = AnthropicProvider("test-key", "claude-haiku-5-5")
    seen: dict[str, Any] = {}

    async def parse(**kwargs: Any) -> Any:
        seen.update(kwargs)
        if isinstance(result, Exception):
            raise result
        return result

    provider._client = SimpleNamespace(messages=SimpleNamespace(parse=parse))  # type: ignore[assignment]
    return provider, seen


async def test_the_request_carries_the_schema_the_budget_and_a_separate_system_prompt() -> None:
    provider, seen = provider_returning(response())

    result = await provider.generate_structured(MESSAGES, Verdict, BUDGET)

    assert result.output == Verdict(intent="incident")
    assert result.model_id == "claude-haiku-5-5"
    assert (result.input_tokens, result.output_tokens) == (150, 9)
    assert seen["system"] == "Classify the question."
    assert seen["messages"] == [{"role": "user", "content": "Why is the queue growing?"}]
    assert seen["output_format"] is Verdict
    assert seen["max_tokens"] == 300
    assert seen["timeout"] == 20
    assert seen["thinking"] == {"type": "disabled"}


async def test_a_refusal_is_reported_as_unavailable() -> None:
    provider, _ = provider_returning(response(stop_reason="refusal", parsed_output=None))

    with pytest.raises(LLMUnavailableError):
        await provider.generate_structured(MESSAGES, Verdict, BUDGET)


async def test_a_truncated_or_missing_object_is_an_output_error() -> None:
    for broken in (response(stop_reason="max_tokens"), response(parsed_output=None)):
        provider, _ = provider_returning(broken)
        with pytest.raises(LLMOutputError):
            await provider.generate_structured(MESSAGES, Verdict, BUDGET)


async def test_an_object_that_does_not_fit_the_schema_is_an_output_error() -> None:
    try:
        Verdict.model_validate({})
    except ValidationError as exc:
        invalid = exc
    provider, _ = provider_returning(invalid)

    with pytest.raises(LLMOutputError):
        await provider.generate_structured(MESSAGES, Verdict, BUDGET)


async def test_an_api_failure_is_reported_as_unavailable_without_the_key() -> None:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    provider, _ = provider_returning(anthropic.APITimeoutError(request=request))

    with pytest.raises(LLMUnavailableError) as raised:
        await provider.generate_structured(MESSAGES, Verdict, BUDGET)

    assert "test-key" not in str(raised.value)


def test_the_anthropic_provider_needs_a_key_and_the_key_is_not_printed() -> None:
    with pytest.raises(ValueError, match="anthropic_api_key"):
        Settings(_env_file=None, llm_provider="anthropic")

    settings = Settings(_env_file=None, llm_provider="anthropic", anthropic_api_key="secret-value")
    assert "secret-value" not in repr(settings)
