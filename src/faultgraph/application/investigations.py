import asyncio
import logging
from datetime import UTC, datetime

from faultgraph.agent.schemas import FinalAnswer, InvestigationRequest
from faultgraph.application.scenario_runs import ScenarioService
from faultgraph.domain.errors import BundleError
from faultgraph.domain.settings import Settings
from faultgraph.ingestion.bundle import load_current_bundle
from faultgraph.scenarios.config import ScenarioConfig
from faultgraph.scenarios.presets import load_presets
from faultgraph.scenarios.replay import load_replays
from faultgraph.storage import db
from faultgraph.wiring import build_investigator, build_searcher, load_embedder, load_reranker

logger = logging.getLogger(__name__)


class LocalInvestigations:
    """Asks questions from the command line and the evaluation runner.

    With a preset, a fresh Scenario Run is created, advanced to `at_seconds` and paused,
    and the investigator observes it as any visitor's Investigation would.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        conn = db.connect(settings.db_path)
        try:
            db.migrate(conn)
        finally:
            conn.close()
        bundle = searcher = None
        try:
            bundle = load_current_bundle(settings.index_root)
            embedder = load_embedder(settings) if settings.local_models else None
            reranker = load_reranker(settings) if settings.local_models else None
            searcher = build_searcher(bundle, embedder, reranker)
        except BundleError as exc:
            logger.warning("no index bundle, documents are unavailable: %s", exc)
        self.index_version = bundle.manifest.index_version if bundle else None
        self._investigator = build_investigator(settings, bundle, searcher)
        self._service = ScenarioService(
            settings,
            load_presets(settings.presets_dir),
            replays=load_replays(settings.replays_dir),
        )

    def ask(
        self,
        question: str,
        preset_id: str | None = None,
        at_seconds: int = 180,
        config: ScenarioConfig | None = None,
    ) -> FinalAnswer:
        context, as_of = None, datetime.now(UTC)
        if preset_id is not None or config is not None:
            _, session = self._service.create_session()
            run = self._service.create_run(session, preset_id, config)
            run = self._service.control(session, run.scenario_run_id, "pause", run.revision)
            if at_seconds > 0:
                self._service.control(
                    session,
                    run.scenario_run_id,
                    "advance",
                    run.revision,
                    advance_ms=at_seconds * 1000,
                )
            context, as_of = self._service.observation_scope(session, run.scenario_run_id)
        request = InvestigationRequest(question=question, as_of=as_of, context=context)
        return asyncio.run(self._investigator.investigate(request))


def render_answer(answer: FinalAnswer) -> str:
    """Plain-text rendering for the terminal."""
    number = {item.evidence_id: position for position, item in enumerate(answer.evidence, 1)}
    lines = [f"Status: {answer.status.value}   (written by: {answer.generation})", ""]
    lines += [answer.summary, ""]
    if answer.clarification_question:
        lines += [f"Needed: {answer.clarification_question}", ""]
    for claim in answer.claims:
        cites = "".join(f"[{number[i]}]" for i in claim.evidence_ids if i in number)
        lines.append(f"- {claim.kind.value}: {claim.text} {cites}")
    if answer.limitations:
        lines += ["", "Limitations:"] + [f"- {item}" for item in answer.limitations]
    if answer.removed_claims:
        lines += ["", "Removed by verification:"]
        lines += [f"- {item.text} ({item.reason})" for item in answer.removed_claims]
    if answer.evidence:
        lines += ["", "Evidence:"]
        for item in answer.evidence:
            text = item.text if len(item.text) <= 160 else item.text[:157] + "..."
            lines.append(f"[{number[item.evidence_id]}] {item.kind.value} {item.source}: {text}")
    usage = answer.usage
    lines += [
        "",
        "Path: " + " > ".join(step.node for step in answer.trace),
        f"Usage: {usage.llm_calls} model calls, {usage.tool_calls} tool calls, "
        f"{usage.searches} searches, {usage.corrective_attempts} corrective attempts, "
        f"{usage.elapsed_ms / 1000:.1f} s",
    ]
    return "\n".join(lines)
