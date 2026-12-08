import time

import anthropic
from anthropic.types import MessageParam
from pydantic import BaseModel, ValidationError

from faultgraph.domain.errors import LLMOutputError, LLMUnavailableError
from faultgraph.providers.llm import Budget, Message, ModelResult


class AnthropicProvider:
    """Structured output from the Claude API, constrained by the schema.

    Thinking is turned off: every call here is a small classification or a short answer
    written from Evidence that code already collected, and the output budget is a few
    hundred tokens that thinking would otherwise share. Claude Haiku 5.5 accepts that;
    a model that cannot turn thinking off is rejected by the API, and the call is then
    reported as unavailable.
    """

    def __init__(self, api_key: str, model: str) -> None:
        self.model_id = model
        # One retry at most: the Investigation has its own deadline.
        self._client = anthropic.AsyncAnthropic(api_key=api_key, max_retries=1)

    async def generate_structured[T: BaseModel](
        self, messages: tuple[Message, ...], schema: type[T], budget: Budget
    ) -> ModelResult[T]:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        turns: list[MessageParam] = []
        for message in messages:
            if message.role == "user":
                turns.append({"role": "user", "content": message.content})
            elif message.role == "assistant":
                turns.append({"role": "assistant", "content": message.content})
        started = time.perf_counter()
        try:
            response = await self._client.messages.parse(
                model=self.model_id,
                max_tokens=budget.max_output_tokens,
                system=system,
                messages=turns,
                thinking={"type": "disabled"},
                output_format=schema,
                timeout=budget.timeout_seconds,
            )
        except ValidationError as exc:
            raise LLMOutputError(str(exc)[:600]) from exc
        except anthropic.APIError as exc:
            raise LLMUnavailableError(f"claude request failed: {type(exc).__name__}") from exc
        if response.stop_reason == "refusal":
            raise LLMUnavailableError("the model declined the request")
        if response.stop_reason == "max_tokens":
            raise LLMOutputError("the model ran out of output tokens before finishing")
        output = response.parsed_output
        if output is None:
            raise LLMOutputError("the model returned no object of the schema")
        usage = response.usage
        return ModelResult[T](
            output=output,
            model_id=self.model_id,
            input_tokens=usage.input_tokens
            + (usage.cache_read_input_tokens or 0)
            + (usage.cache_creation_input_tokens or 0),
            output_tokens=usage.output_tokens,
            usage_is_estimated=False,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
