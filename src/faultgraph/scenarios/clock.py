"""Virtual clock of a Scenario Run. Pure: the wall time is always passed in."""

from typing import Literal

from faultgraph.domain.models import StrictModel

ALLOWED_SPEEDS = (1, 5, 10, 30)
DEFAULT_SPEED = 10


class ClockState(StrictModel):
    """`virtual_elapsed_ms` is the virtual time at the last change, not the current time."""

    horizon_ms: int
    virtual_elapsed_ms: int = 0
    speed: int = DEFAULT_SPEED
    resumed_at_wall_ms: int | None = None

    @property
    def running(self) -> bool:
        return self.resumed_at_wall_ms is not None


def now_ms(state: ClockState, wall_ms: int) -> int:
    """Current virtual time. A wall clock that moved backwards adds nothing."""
    if state.resumed_at_wall_ms is None:
        return min(state.horizon_ms, state.virtual_elapsed_ms)
    elapsed = max(0, wall_ms - state.resumed_at_wall_ms) * state.speed
    return min(state.horizon_ms, state.virtual_elapsed_ms + elapsed)


def status(state: ClockState, wall_ms: int) -> Literal["running", "paused", "finished"]:
    if now_ms(state, wall_ms) >= state.horizon_ms:
        return "finished"
    return "running" if state.running else "paused"


def _settle(state: ClockState, wall_ms: int) -> ClockState:
    return state.model_copy(
        update={"virtual_elapsed_ms": now_ms(state, wall_ms), "resumed_at_wall_ms": None}
    )


def pause(state: ClockState, wall_ms: int) -> ClockState:
    return _settle(state, wall_ms)


def resume(state: ClockState, wall_ms: int) -> ClockState:
    settled = _settle(state, wall_ms)
    if settled.virtual_elapsed_ms >= settled.horizon_ms:
        return settled
    return settled.model_copy(update={"resumed_at_wall_ms": wall_ms})


def set_speed(state: ClockState, wall_ms: int, speed: int) -> ClockState:
    if speed not in ALLOWED_SPEEDS:
        raise ValueError(f"speed must be one of {ALLOWED_SPEEDS}")
    was_running = state.running
    changed = _settle(state, wall_ms).model_copy(update={"speed": speed})
    return resume(changed, wall_ms) if was_running else changed


def advance(state: ClockState, wall_ms: int, by_ms: int) -> ClockState:
    if by_ms <= 0:
        raise ValueError("advance must be positive")
    was_running = state.running
    settled = _settle(state, wall_ms)
    moved = settled.model_copy(
        update={"virtual_elapsed_ms": min(settled.horizon_ms, settled.virtual_elapsed_ms + by_ms)}
    )
    return resume(moved, wall_ms) if was_running else moved
