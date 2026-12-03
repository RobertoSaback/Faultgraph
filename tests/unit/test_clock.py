import pytest

from faultgraph.scenarios.clock import (
    ClockState,
    advance,
    now_ms,
    pause,
    resume,
    set_speed,
    status,
)

START = 1_000_000


def _running(speed: int = 10) -> ClockState:
    return resume(ClockState(horizon_ms=300_000, speed=speed), START)


def test_time_advances_by_wall_time_times_speed_up_to_the_horizon() -> None:
    clock = _running()
    assert now_ms(clock, START) == 0
    assert now_ms(clock, START + 2_000) == 20_000
    assert now_ms(clock, START + 60_000) == 300_000
    assert status(clock, START + 2_000) == "running"
    assert status(clock, START + 60_000) == "finished"


def test_pause_freezes_time_and_resume_continues_from_there() -> None:
    paused = pause(_running(), START + 2_000)
    assert now_ms(paused, START + 50_000) == 20_000
    assert status(paused, START + 50_000) == "paused"
    resumed = resume(paused, START + 50_000)
    assert now_ms(resumed, START + 51_000) == 30_000


def test_a_wall_clock_that_goes_backwards_adds_nothing() -> None:
    assert now_ms(_running(), START - 5_000) == 0


def test_speed_changes_keep_the_time_already_elapsed() -> None:
    faster = set_speed(_running(speed=1), START + 10_000, 30)
    assert now_ms(faster, START + 10_000) == 10_000
    assert now_ms(faster, START + 11_000) == 40_000
    with pytest.raises(ValueError):
        set_speed(_running(), START, 1000)
    assert not set_speed(pause(_running(), START), START, 5).running


def test_advance_jumps_forward_and_stops_at_the_horizon() -> None:
    paused = pause(_running(), START)
    assert now_ms(advance(paused, START, 60_000), START) == 60_000
    assert now_ms(advance(paused, START, 900_000), START) == 300_000
    assert advance(_running(), START, 1_000).running
    with pytest.raises(ValueError):
        advance(paused, START, 0)


def test_a_finished_clock_does_not_resume() -> None:
    finished = pause(_running(), START + 60_000)
    assert not resume(finished, START + 61_000).running
