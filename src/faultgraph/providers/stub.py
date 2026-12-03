from collections.abc import Callable, Mapping, Sequence

from pydantic import BaseModel

from faultgraph.domain.errors import LLMUnavailableError
from faultgraph.providers.llm import Budget, Message, ModelResult

Scripted = BaseModel | Exception | Callable[[tuple[Message, ...]], BaseModel]


class StubLLMProvider:
    """Scripted answers per schema, for tests and CI. Never used to serve visitors."""

    model_id = "stub"

    def __init__(self, script: Mapping[type[BaseModel], Sequence[Scripted]]) -> None:
        self._script = {schema: list(items) for schema, items in script.items()}
        self.calls: list[tuple[type[BaseModel], tuple[Message, ...]]] = []

    async def generate_structured[T: BaseModel](
        self, messages: tuple[Message, ...], schema: type[T], budget: Budget
    ) -> ModelResult[T]:
        self.calls.append((schema, messages))
        queue = self._script.get(schema)
        if not queue:
            raise LLMUnavailableError(f"nothing scripted for {schema.__name__}")
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        output = item if isinstance(item, BaseModel) else item(messages)
        assert isinstance(output, schema)
        return ModelResult[T](
            output=output,
            model_id=self.model_id,
            input_tokens=sum(len(m.content) // 4 for m in messages),
            output_tokens=len(output.model_dump_json()) // 4,
            usage_is_estimated=True,
            latency_ms=0,
        )
