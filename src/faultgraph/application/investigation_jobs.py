"""Investigations as durable jobs: the request side and the worker side."""

import asyncio
import contextlib
import hashlib
import logging
import secrets
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime

from pydantic import JsonValue

from faultgraph.agent.investigator import Investigator
from faultgraph.agent.schemas import FinalAnswer, InvestigationRequest, TraceStep
from faultgraph.application.scenario_runs import ScenarioService, wall_clock_ms
from faultgraph.domain.enums import DataMode, InvestigationStatus
from faultgraph.domain.errors import NotFoundError
from faultgraph.domain.settings import Settings
from faultgraph.providers.telemetry import ObservationContext
from faultgraph.scenarios.topology import RESOURCE_IDS
from faultgraph.storage import db, investigation_store, scenario_store
from faultgraph.storage.investigation_store import (
    Claim,
    InvestigationEvent,
    InvestigationRow,
    Limits,
)
from faultgraph.storage.scenario_store import SessionRow

logger = logging.getLogger(__name__)
# How often the worker deletes the data of expired sessions.
RETENTION_INTERVAL_MS = 60_000
_PRIVATE_FIELDS = {"trace"}


class InvestigationService:
    """What a session may do with Investigations. Every method enforces ownership."""

    def __init__(
        self,
        settings: Settings,
        scenarios: ScenarioService,
        index_version: Callable[[], str | None],
        now: Callable[[], int] = wall_clock_ms,
    ) -> None:
        self._settings = settings
        self._scenarios = scenarios
        self._index_version = index_version
        self._now = now

    def create(
        self,
        session: SessionRow,
        question: str,
        scenario_run_id: str | None,
        idempotency_key: str | None,
    ) -> tuple[InvestigationRow, bool]:
        """Queue an Investigation. Nothing slow happens here: no model, no search."""
        visible = None
        if scenario_run_id is not None:
            # Freezes what may be observed: this run, up to its clock right now.
            context, _ = self._scenarios.observation_scope(session, scenario_run_id)
            visible = context.visible_until_ms
        body_hash = hashlib.sha256(f"{scenario_run_id}\n{question}".encode()).hexdigest()
        conn = db.connect(self._settings.db_path)
        try:
            return investigation_store.create(
                conn,
                session.session_id,
                question,
                scenario_run_id,
                visible,
                None,
                self._index_version(),
                Limits(
                    per_session_per_day=self._settings.max_investigations_per_session_per_day,
                    global_per_day=self._settings.max_investigations_global_per_day,
                    max_queued=self._settings.max_queued_investigations,
                ),
                self._now(),
                idempotency_key,
                body_hash,
            )
        finally:
            conn.close()

    def get(self, session: SessionRow, investigation_id: str) -> InvestigationRow:
        conn = db.connect(self._settings.db_path)
        try:
            row = investigation_store.get(conn, session.session_id, investigation_id)
        finally:
            conn.close()
        if row is None:
            raise NotFoundError("unknown investigation")
        return row

    def list_recent(self, session: SessionRow) -> list[InvestigationRow]:
        conn = db.connect(self._settings.db_path)
        try:
            return investigation_store.list_for_session(conn, session.session_id)
        finally:
            conn.close()

    def events(
        self, session: SessionRow, investigation_id: str, after_seq: int, limit: int = 200
    ) -> tuple[InvestigationRow, list[InvestigationEvent]]:
        row = self.get(session, investigation_id)
        conn = db.connect(self._settings.db_path)
        try:
            events = investigation_store.list_events(conn, investigation_id, after_seq, limit)
        finally:
            conn.close()
        return row, events

    def evidence(
        self, session: SessionRow, investigation_id: str, evidence_id: str
    ) -> dict[str, JsonValue]:
        conn = db.connect(self._settings.db_path)
        try:
            content = investigation_store.get_evidence(
                conn, session.session_id, investigation_id, evidence_id
            )
        finally:
            conn.close()
        if content is None:
            raise NotFoundError("unknown evidence")
        return content

    def cancel(self, session: SessionRow, investigation_id: str) -> InvestigationRow:
        conn = db.connect(self._settings.db_path)
        try:
            row = investigation_store.request_cancel(
                conn, session.session_id, investigation_id, self._now()
            )
        finally:
            conn.close()
        if row is None:
            raise NotFoundError("unknown investigation")
        return row

    def quota(self, session: SessionRow) -> dict[str, int]:
        conn = db.connect(self._settings.db_path)
        try:
            used, used_globally = investigation_store.quota_used(
                conn, session.session_id, self._now()
            )
        finally:
            conn.close()
        settings = self._settings
        return {
            "investigations_left_today": max(
                0,
                min(
                    settings.max_investigations_per_session_per_day - used,
                    settings.max_investigations_global_per_day - used_globally,
                ),
            )
        }


class Worker:
    """Claims queued Investigations and runs them, one lease each.

    Model and tool calls happen outside any transaction. A heartbeat extends the lease
    and notices a cancellation request; the terminal write names the lease token, so a
    worker that lost its lease cannot overwrite the outcome.
    """

    def __init__(
        self,
        settings: Settings,
        investigator: Investigator,
        now: Callable[[], int] = wall_clock_ms,
        heartbeat_seconds: float | None = None,
        poll_seconds: float = 0.5,
    ) -> None:
        self._settings = settings
        self._investigator = investigator
        self._now = now
        self._lease_ms = settings.lease_seconds * 1000
        self._heartbeat_seconds = heartbeat_seconds or settings.lease_seconds / 5
        self._poll_seconds = poll_seconds
        self.worker_id = "wrk_" + secrets.token_hex(6)
        self._next_retention_ms = 0

    async def run_forever(self) -> None:
        running: set[asyncio.Task[None]] = set()
        try:
            while True:
                self.housekeeping()
                while len(running) < self._settings.max_concurrent_investigations:
                    claim = self.claim()
                    if claim is None:
                        break
                    task = asyncio.create_task(self.run(claim))
                    running.add(task)
                    task.add_done_callback(running.discard)
                await asyncio.sleep(self._poll_seconds)
        finally:
            for task in running:
                task.cancel()
            await asyncio.gather(*running, return_exceptions=True)

    async def run_once(self) -> str | None:
        """Process at most one Investigation. Returns its id, or None if none was queued."""
        self.housekeeping()
        claim = self.claim()
        if claim is None:
            return None
        await self.run(claim)
        return claim.investigation.investigation_id

    def housekeeping(self) -> list[str]:
        conn = db.connect(self._settings.db_path)
        try:
            now = self._now()
            investigation_store.worker_seen(conn, self.worker_id, now)
            reaped = investigation_store.reap_expired(conn, now)
            if now >= self._next_retention_ms:
                self._next_retention_ms = now + RETENTION_INTERVAL_MS
                self.retention(conn, now)
            return reaped
        finally:
            conn.close()

    def retention(self, conn: sqlite3.Connection, now: int) -> None:
        """Delete what expired sessions left behind, and counters no limit reads any more."""
        cutoff = now - self._settings.expired_session_retention_seconds * 1000
        purged = scenario_store.purge_expired_sessions(conn, cutoff)
        pruned = investigation_store.prune_counters(conn, now)
        if purged or pruned:
            logger.info(
                "retention: %d expired sessions deleted, %d old rows pruned", purged, pruned
            )

    def claim(self) -> Claim | None:
        conn = db.connect(self._settings.db_path)
        try:
            return investigation_store.claim_next(
                conn, self._now(), self._lease_ms, self._settings.max_concurrent_investigations
            )
        finally:
            conn.close()

    async def run(self, claim: Claim) -> None:
        investigation = claim.investigation
        investigation_id, token = investigation.investigation_id, claim.lease_token
        state = {"cancelled": False, "lost": False}

        async def on_step(step: TraceStep) -> None:
            self._event(
                investigation_id,
                token,
                "stage.completed",
                {"stage": step.node, "elapsed_ms": step.elapsed_ms, **step.detail},
            )

        work = asyncio.create_task(self._investigate(investigation, on_step))

        async def keep_lease() -> None:
            while True:
                await asyncio.sleep(self._heartbeat_seconds)
                conn = db.connect(self._settings.db_path)
                try:
                    ours, cancel = investigation_store.heartbeat(
                        conn, investigation_id, token, self._now(), self._lease_ms
                    )
                finally:
                    conn.close()
                if not ours or cancel:
                    state["lost"], state["cancelled"] = not ours, cancel
                    work.cancel()
                    return

        heartbeat = asyncio.create_task(keep_lease())
        answer: FinalAnswer | None = None
        failure: str | None = None
        try:
            answer = await work
        except asyncio.CancelledError:
            if not (state["cancelled"] or state["lost"]):
                # The worker itself is shutting down: leave the lease to expire.
                raise
        except NotFoundError:
            failure = "the scenario run no longer exists"
        except Exception as exc:
            logger.exception("investigation %s failed", investigation_id)
            failure = f"internal error: {type(exc).__name__}"
        finally:
            heartbeat.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await heartbeat

        if state["lost"]:
            return  # another actor owns the outcome now
        if state["cancelled"]:
            self._finish(investigation_id, token, InvestigationStatus.CANCELLED, None, {}, 0)
        elif answer is None:
            self._finish(
                investigation_id,
                token,
                InvestigationStatus.FAILED,
                None,
                {},
                0,
                {"reason": failure or "no answer", "retryable": False},
            )
        else:
            result = answer.model_dump(mode="json")
            self._finish(
                investigation_id,
                token,
                answer.status,
                result,
                {item["evidence_id"]: item for item in result["evidence"]},
                answer.usage.input_tokens + answer.usage.output_tokens,
                {"generation": answer.generation, "claims": len(answer.claims)},
            )

    async def _investigate(
        self, investigation: InvestigationRow, on_step: Callable[[TraceStep], object]
    ) -> FinalAnswer:
        context = None
        as_of = datetime.fromtimestamp(investigation.created_at_wall_ms / 1000, UTC)
        if investigation.scenario_run_id is not None:
            conn = db.connect(self._settings.db_path)
            try:
                run = scenario_store.get_run(
                    conn, investigation.session_id, investigation.scenario_run_id
                )
            finally:
                conn.close()
            if run is None or investigation.visible_until_ms is None:
                raise NotFoundError("unknown scenario run")
            visible = investigation.visible_until_ms
            context = ObservationContext(
                session_id=investigation.session_id,
                scenario_run_id=investigation.scenario_run_id,
                snapshot_id=f"snap_{investigation.scenario_run_id[4:12]}_{visible}",
                data_mode=DataMode(run.data_mode),
                visible_until_ms=visible,
                allowed_resource_ids=RESOURCE_IDS,
            )
            as_of = datetime.fromtimestamp((run.created_at_wall_ms + visible) / 1000, UTC)
        request = InvestigationRequest(
            question=investigation.question, as_of=as_of, context=context
        )
        return await self._investigator.investigate(request, on_step)  # type: ignore[arg-type]

    def _event(
        self, investigation_id: str, token: str, event_type: str, payload: dict[str, JsonValue]
    ) -> None:
        conn = db.connect(self._settings.db_path)
        try:
            investigation_store.append_event(
                conn, investigation_id, token, event_type, payload, self._now()
            )
        finally:
            conn.close()

    def _finish(
        self,
        investigation_id: str,
        token: str,
        status: InvestigationStatus,
        result: dict[str, JsonValue] | None,
        evidence: dict[str, dict[str, JsonValue]],
        tokens: int,
        payload: dict[str, JsonValue] | None = None,
    ) -> None:
        conn = db.connect(self._settings.db_path)
        try:
            written = investigation_store.finish(
                conn,
                investigation_id,
                token,
                status,
                result,
                evidence,
                tokens,
                self._now(),
                payload,
            )
        finally:
            conn.close()
        if not written:
            logger.warning("investigation %s: lease was lost, result discarded", investigation_id)


def public_answer(row: InvestigationRow) -> dict[str, JsonValue] | None:
    """The stored answer without its trace, which has its own route."""
    if row.result is None:
        return None
    return {key: value for key, value in row.result.items() if key not in _PRIVATE_FIELDS}
