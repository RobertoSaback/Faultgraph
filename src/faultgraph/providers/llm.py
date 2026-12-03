from typing import Literal, Protocol

from pydantic import BaseModel, Field

from faultgraph.domain.models import StrictModel


class Message(StrictModel):
    role: Literal["system", "user"]
    content: str


class Budget(StrictModel):
    max_input_tokens: int = Field(ge=1)
    max_output_tokens: int = Field(ge=1)
    timeout_seconds: float = Field(gt=0)


class ModelResult[T: BaseModel](StrictModel):
    output: T
    model_id: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    usage_is_estimated: bool
    latency_ms: int = Field(ge=0)


class LLMProvider(Protocol):
    """Structured generation. The caller owns prompts, schemas and budgets."""

    async def generate_structured[T: BaseModel](
        self, messages: tuple[Message, ...], schema: type[T], budget: Budget
    ) -> ModelResult[T]: ...
