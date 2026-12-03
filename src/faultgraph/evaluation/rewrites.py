import asyncio
import json
from pathlib import Path

from faultgraph.agent import prompts
from faultgraph.agent.planner import normalise_rewrite
from faultgraph.agent.schemas import RewritePlan
from faultgraph.domain.errors import FaultGraphError
from faultgraph.domain.settings import Settings
from faultgraph.evaluation.dataset import RetrievalDataset
from faultgraph.providers.llm import Budget, Message
from faultgraph.scenarios.topology import RESOURCES
from faultgraph.wiring import build_llm


def write_rewrites(
    settings: Settings, dataset: RetrievalDataset, path: Path
) -> dict[str, list[str]]:
    """Rewrite every answerable query with the configured model and save the variants.

    A query whose rewrite fails keeps no variants, so E4 searches only its original text.
    The saved file is the exact input of the E4 run, and is reused while the model and
    the prompt version stay the same.
    """
    llm = build_llm(settings)
    if path.exists():
        saved = json.loads(path.read_text("utf-8"))
        if (saved.get("model"), saved.get("prompt_version")) == (
            llm.model_id,
            prompts.PROMPT_VERSION,
        ):
            reused: dict[str, list[str]] = saved["rewrites"]
            return reused
    resources = sorted(resource.resource_id for resource in RESOURCES)
    budget = Budget(
        max_input_tokens=settings.llm_context_tokens,
        max_output_tokens=300,
        timeout_seconds=settings.llm_timeout_seconds,
    )

    async def rewrite(text: str) -> list[str]:
        messages = (
            Message(role="system", content=prompts.REWRITE_SYSTEM),
            Message(role="user", content=prompts.rewrite_user(text, resources)),
        )
        try:
            result = await llm.generate_structured(messages, RewritePlan, budget)
        except FaultGraphError:
            return []
        plan = normalise_rewrite(result.output, text, {})
        return [plan.semantic_query, *plan.lexical_queries]

    async def run() -> dict[str, list[str]]:
        return {q.query_id: await rewrite(q.text) for q in dataset.queries if q.answerable}

    rewrites = asyncio.run(run())
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "model": llm.model_id,
        "prompt_version": prompts.PROMPT_VERSION,
        "rewrites": rewrites,
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", "utf-8")
    return rewrites
