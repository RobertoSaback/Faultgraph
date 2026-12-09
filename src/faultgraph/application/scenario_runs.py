import hashlib
import secrets
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal

from faultgraph.domain.enums import DataMode
from faultgraph.domain.errors import ConflictError, NotFoundError, QuotaExceededError
from faultgraph.domain.models import StrictModel
from faultgraph.domain.settings import Settings
from faultgraph.providers.telemetry import ObservationContext
from faultgraph.scenarios import clock as virtual_clock
from faultgraph.scenarios.clock import ClockState
from faultgraph.scenarios.config import ScenarioConfig, TelemetryGaps
from faultgraph.scenarios.engine import ENGINE_VERSION, MetricPoint, ObservableEvent, simulate
from faultgraph.scenarios.presets import Preset
from faultgraph.scenarios.projection import answer_key, apply_gaps
from faultgraph.scenarios.replay import Replay, ReplayManifest
from faultgraph.scenarios.topology import RESOURCE_IDS
from faultgraph.storage import db, investigation_store, scenario_store
from faultgraph.storage.scenario_store import ScenarioRunRow, SessionRow

ControlAction = Literal["pause", "resume", "set_speed", "advance", "reset"]
_DAY_MS = 24 * 60 * 60 * 1000


def wall_clock_ms() -> int:
    return time.time_ns() // 1_000_000


class ScenarioRunView(StrictModel):
    """What the owner of a Scenario Run may see. Never includes the Answer Key."""

    scenario_run_id: str
    status: Literal["running", "paused", "finished", "cancelled"]
    data_mode: Literal["simulated", "replay"] = "simulated"
    preset_id: str | None
    replay_id: str | None = None
    config: dict[str, object] | None
    virtual_now_ms: int
    horizon_ms: int
    speed: int
    revision: int
    metric_period_s: int = 10
    unavailable: dict[str, object]


class ScenarioService:
    """Sessions and Scenario Runs. Every method that takes a session enforces ownership."""

    def __init__(
        self,
        settings: Settings,
        presets: dict[str, Preset],
        now: Callable[[], int] = wall_clock_ms,
        replays: dict[str, Replay] | None = None,
    ) -> None:
        self._settings = settings
        self._presets = presets
        self._replays = replays or {}
        self._now = now

    @property
    def presets(self) -> tuple[Preset, ...]:
        return tuple(self._presets.values())

    @property
    def replays(self) -> tuple[ReplayManifest, ...]:
        return tuple(replay.manifest for replay in self._replays.values())

    # Sessions

    def create_session(self) -> tuple[str, SessionRow]:
        """Return the secret token for the cookie and the stored session."""
        token = secrets.token_urlsafe(32)
        session_id = self._session_id(token)
        now = self._now()
        conn = db.connect(self._settings.db_path)
        try:
            scenario_store.create_session(
                conn,
                session_id,
                now,
                self._settings.session_ttl_seconds,
                global_per_day=self._settings.max_sessions_global_per_day,
            )
            session = scenario_store.get_session(conn, session_id, now)
        finally:
            conn.close()
        assert session is not None
        return token, session

    def resolve_session(self, token: str) -> SessionRow | None:
        conn = db.connect(self._settings.db_path)
        try:
            return scenario_store.get_session(conn, self._session_id(token), self._now())
        finally:
            conn.close()

    def _run_limits(self) -> scenario_store.RunLimits:
        return scenario_store.RunLimits(
            per_session_per_day=self._settings.max_scenario_runs_per_session_per_day,
            global_per_day=self._settings.max_scenario_runs_global_per_day,
        )

    @staticmethod
    def _session_id(token: str) -> str:
        # Only a digest of the token is stored, so a database leak does not leak sessions.
        return "ses_" + hashlib.sha256(token.encode()).hexdigest()[:32]

    # Scenario Runs

    def create_run(
        self, session: SessionRow, preset_id: str | None, config: ScenarioConfig | None
    ) -> ScenarioRunView:
        if (preset_id is None) == (config is None):
            raise ConflictError("give exactly one of preset_id or config")
        if preset_id is not None:
            preset = self._presets.get(preset_id)
            if preset is None:
                raise NotFoundError("unknown preset")
            config, deployments, gaps = preset.config, preset.deployments, preset.gaps
        else:
            preset, deployments, gaps = None, (), TelemetryGaps()
        assert config is not None

        now = self._now()
        conn = db.connect(self._settings.db_path)
        try:
            # Refuse early, before simulating. The check that counts is made again in the
            # transaction that stores the run.
            used = scenario_store.count_runs_since(conn, session.session_id, now - _DAY_MS)
            if used >= self._settings.max_scenario_runs_per_session_per_day:
                raise QuotaExceededError("daily scenario run limit reached for this session")
            result = simulate(config, deployments)
            events, metrics = apply_gaps(result, gaps)
            run = ScenarioRunRow(
                scenario_run_id="scn_" + secrets.token_hex(12),
                session_id=session.session_id,
                status="active",
                preset_id=preset.preset_id if preset else None,
                preset_version=preset.version if preset else None,
                public_config=None if preset else config.model_dump(mode="json"),
                unavailable={
                    "logs": list(gaps.logs_unavailable_for),
                    "deployments": gaps.deployments_unavailable,
                    "metrics": [list(pair) for pair in gaps.metrics_unavailable],
                },
                clock=virtual_clock.resume(
                    ClockState(horizon_ms=config.virtual_duration_s * 1000), now
                ),
                revision=0,
                created_at_wall_ms=now,
            )
            scenario_store.insert_run(
                conn,
                run,
                seed=config.seed,
                engine_version=ENGINE_VERSION,
                private_config={
                    "config": config.model_dump(mode="json"),
                    "deployments": [d.model_dump(mode="json") for d in deployments],
                    "gaps": gaps.model_dump(mode="json"),
                },
                answer_key=answer_key(config, result.summary, gaps),
                events=events,
                metrics=metrics,
                limits=self._run_limits(),
            )
        finally:
            conn.close()
        return self._view(run, now)

    def get_run(self, session: SessionRow, run_id: str) -> ScenarioRunView:
        return self._view(self._load(session, run_id), self._now())

    def control(
        self,
        session: SessionRow,
        run_id: str,
        action: ControlAction,
        expected_revision: int,
        speed: int | None = None,
        advance_ms: int | None = None,
    ) -> ScenarioRunView:
        run = self._load(session, run_id)
        if run.status == "cancelled":
            raise ConflictError("the scenario run was cancelled")
        if run.revision != expected_revision:
            raise ConflictError("the scenario run changed; reload it and try again")
        now = self._now()
        try:
            if action == "pause":
                clock = virtual_clock.pause(run.clock, now)
            elif action == "resume":
                clock = virtual_clock.resume(run.clock, now)
            elif action == "set_speed":
                clock = virtual_clock.set_speed(run.clock, now, speed or 0)
            elif action == "advance":
                clock = virtual_clock.advance(run.clock, now, advance_ms or 0)
            else:
                clock = virtual_clock.pause(run.clock, now)
        except ValueError as exc:
            raise ConflictError(str(exc)) from exc

        conn = db.connect(self._settings.db_path)
        try:
            updated = scenario_store.update_clock(
                conn, run_id, expected_revision, clock, cancelled=action == "reset"
            )
        finally:
            conn.close()
        if not updated:
            raise ConflictError("the scenario run changed; reload it and try again")
        if action == "reset":
            # Work in progress about the discarded run is cancelled; finished answers stay.
            conn = db.connect(self._settings.db_path)
            try:
                investigation_store.cancel_for_scenario_run(conn, run_id, now)
            finally:
                conn.close()
            # A reset never rewinds: it cancels this run and starts a fresh one.
            config = ScenarioConfig.model_validate(run.public_config) if run.public_config else None
            if run.replay_id is not None:
                return self.create_replay_run(session, run.replay_id)
            return self.create_run(session, run.preset_id, config)
        return self.get_run(session, run_id)

    def create_replay_run(self, session: SessionRow, replay_id: str) -> ScenarioRunView:
        """Start a run that reproduces a Replay under the virtual clock."""
        replay = self._replays.get(replay_id)
        if replay is None:
            raise NotFoundError("unknown replay")
        manifest = replay.manifest
        now = self._now()
        conn = db.connect(self._settings.db_path)
        try:
            # Refuse early, before simulating. The check that counts is made again in the
            # transaction that stores the run.
            used = scenario_store.count_runs_since(conn, session.session_id, now - _DAY_MS)
            if used >= self._settings.max_scenario_runs_per_session_per_day:
                raise QuotaExceededError("daily scenario run limit reached for this session")
            run = ScenarioRunRow(
                scenario_run_id="scn_" + secrets.token_hex(12),
                session_id=session.session_id,
                status="active",
                preset_id=None,
                preset_version=None,
                public_config=None,
                unavailable=manifest.unavailable,
                clock=virtual_clock.resume(ClockState(horizon_ms=manifest.duration_s * 1000), now),
                revision=0,
                created_at_wall_ms=now,
                data_mode=DataMode.REPLAY.value,
                replay_id=replay_id,
                metric_period_s=manifest.metric_period_s,
            )
            # A Replay has no Answer Key: nobody injected anything the system knows about.
            scenario_store.insert_run(
                conn,
                run,
                seed=0,
                engine_version=f"replay:{replay_id}",
                private_config={},
                answer_key={},
                events=replay.events,
                metrics=replay.metrics,
                limits=self._run_limits(),
            )
        finally:
            conn.close()
        return self._view(run, now)

    def events(
        self, session: SessionRow, run_id: str, after_seq: int, limit: int
    ) -> tuple[ScenarioRunView, list[ObservableEvent]]:
        run = self._load(session, run_id)
        view = self._view(run, self._now())
        conn = db.connect(self._settings.db_path)
        try:
            events = scenario_store.list_events(
                conn, run_id, view.virtual_now_ms, after_seq=after_seq, limit=limit
            )
        finally:
            conn.close()
        return view, events

    def latest_events(
        self,
        session: SessionRow,
        run_id: str,
        count: int,
        severities: tuple[str, ...] = (),
        resource_id: str | None = None,
    ) -> tuple[ScenarioRunView, list[ObservableEvent]]:
        """The most recent visible events, oldest first."""
        run = self._load(session, run_id)
        view = self._view(run, self._now())
        conn = db.connect(self._settings.db_path)
        try:
            events = scenario_store.list_events(
                conn,
                run_id,
                view.virtual_now_ms,
                limit=count,
                resource_id=resource_id,
                newest_first=True,
                severities=severities,
            )
        finally:
            conn.close()
        return view, events[::-1]

    def all_metrics(
        self, session: SessionRow, run_id: str
    ) -> tuple[ScenarioRunView, list[MetricPoint]]:
        run = self._load(session, run_id)
        view = self._view(run, self._now())
        conn = db.connect(self._settings.db_path)
        try:
            points = scenario_store.list_all_metric_points(conn, run_id, view.virtual_now_ms)
        finally:
            conn.close()
        return view, points

    def metrics(
        self, session: SessionRow, run_id: str, resource_id: str, metric: str
    ) -> tuple[ScenarioRunView, list[MetricPoint]]:
        run = self._load(session, run_id)
        view = self._view(run, self._now())
        conn = db.connect(self._settings.db_path)
        try:
            points = scenario_store.list_metric_points(
                conn, run_id, view.virtual_now_ms, resource_id, metric
            )
        finally:
            conn.close()
        return view, points

    def observation_scope(
        self, session: SessionRow, run_id: str
    ) -> tuple[ObservationContext, datetime]:
        """Freeze what an Investigation may observe: this run, up to the clock right now."""
        run = self._load(session, run_id)
        if run.status == "cancelled":
            raise ConflictError("the scenario run was cancelled")
        visible = virtual_clock.now_ms(run.clock, self._now())
        context = ObservationContext(
            session_id=session.session_id,
            scenario_run_id=run_id,
            snapshot_id=f"snap_{run_id[4:12]}_{visible}",
            data_mode=DataMode(run.data_mode),
            visible_until_ms=visible,
            allowed_resource_ids=RESOURCE_IDS,
        )
        as_of = datetime.fromtimestamp((run.created_at_wall_ms + visible) / 1000, UTC)
        return context, as_of

    def _load(self, session: SessionRow, run_id: str) -> ScenarioRunRow:
        conn = db.connect(self._settings.db_path)
        try:
            run = scenario_store.get_run(conn, session.session_id, run_id)
        finally:
            conn.close()
        if run is None:
            # Same answer for "does not exist" and "belongs to someone else".
            raise NotFoundError("unknown scenario run")
        return run

    @staticmethod
    def _view(run: ScenarioRunRow, now: int) -> ScenarioRunView:
        cancelled = run.status == "cancelled"
        return ScenarioRunView(
            scenario_run_id=run.scenario_run_id,
            status="cancelled" if cancelled else virtual_clock.status(run.clock, now),
            data_mode="replay" if run.replay_id else "simulated",
            preset_id=run.preset_id,
            replay_id=run.replay_id,
            config=run.public_config,
            virtual_now_ms=virtual_clock.now_ms(run.clock, now),
            horizon_ms=run.clock.horizon_ms,
            speed=run.clock.speed,
            revision=run.revision,
            metric_period_s=run.metric_period_s,
            unavailable=run.unavailable,
        )
