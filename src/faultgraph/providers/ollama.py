import time

import httpx
from pydantic import BaseModel, ValidationError

from faultgraph.domain.errors import LLMOutputError, LLMUnavailableError
from faultgraph.providers.llm import Budget, Message, ModelResult


class OllamaProvider:
    """Structured output from a local Ollama server, constrained by the JSON schema."""

    def __init__(self, base_url: str, model: str, context_tokens: int) -> None:
        self.model_id = model
        self._base_url = base_url.rstrip("/")
        self._context_tokens = context_tokens

    async def generate_structured[T: BaseModel](
        self, messages: tuple[Message, ...], schema: type[T], budget: Budget
    ) -> ModelResult[T]:
        body = {
            "model": self.model_id,
            "stream": False,
            "think": False,
            "format": schema.model_json_schema(),
            "messages": [message.model_dump() for message in messages],
            "options": {
                "temperature": 0,
                "seed": 0,
                "num_ctx": min(self._context_tokens, budget.max_input_tokens),
                "num_predict": budget.max_output_tokens,
            },
        }
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=budget.timeout_seconds) as client:
                response = await client.post(f"{self._base_url}/api/chat", json=body)
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise LLMUnavailableError(f"ollama request failed: {type(exc).__name__}") from exc
        content = (payload.get("message") or {}).get("content") or ""
        if payload.get("done_reason") == "length":
            raise LLMOutputError("the model ran out of output tokens before finishing")
        try:
            output = schema.model_validate_json(content)
        except ValidationError as exc:
            raise LLMOutputError(str(exc)[:600]) from exc
        return ModelResult[T](
            output=output,
            model_id=self.model_id,
            input_tokens=int(payload.get("prompt_eval_count") or 0),
            output_tokens=int(payload.get("eval_count") or 0),
            usage_is_estimated=False,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
