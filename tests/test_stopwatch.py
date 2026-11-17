"""Unit tests for the Stopwatch (deterministic, using a fake clock)."""

from tasktimer import Stopwatch


def test_new_stopwatch_is_stopped(clock):
    sw = Stopwatch(clock)
    assert not sw.is_running and not sw.is_paused and not sw.is_active
    assert sw.elapsed() == 0.0


def test_start_pause_resume_accumulates(clock):
    sw = Stopwatch(clock)
    sw.start()
    clock.advance(5)
    assert sw.is_running and sw.elapsed() == 5

    sw.pause()
    clock.advance(100)  # time while paused doesn't count
    assert sw.is_paused and not sw.is_running and sw.is_active
    assert sw.elapsed() == 5

    sw.resume()
    clock.advance(2)
    assert sw.elapsed() == 7


def test_start_restarts_from_zero(clock):
    sw = Stopwatch(clock)
    sw.start()
    clock.advance(5)
    sw.pause()
    sw.start()
    clock.advance(1)
    assert sw.elapsed() == 1


def test_reset_stops_and_discards(clock):
    sw = Stopwatch(clock)
    sw.start()
    clock.advance(5)
    sw.reset()
    assert not sw.is_active
    assert sw.elapsed() == 0.0
