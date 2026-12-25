"""A cron job's own ``timeout_seconds`` drives the watchdog and the Codex app-server turn."""

from __future__ import annotations

import types

import pytest

from agent.codex_runtime import _codex_turn_timeout_kwargs
from cron import scheduler


@pytest.mark.parametrize("job, expected", [
    ({"timeout_seconds": 1800}, 1800.0),
    ({"cron_timeout_seconds": "900"}, 900.0),
    ({"timeout_seconds": 0}, 0.0),
    ({}, 42.0),
    ({"timeout_seconds": "soon"}, 42.0),
    ({"timeout_seconds": -1}, 42.0),
    ({"timeout_seconds": "nan"}, 42.0),
])
def test_job_limit_overrides_the_global_one(monkeypatch, job, expected):
    monkeypatch.setattr(scheduler, "_cron_inactivity_seconds", lambda: 42.0)
    assert scheduler._job_inactivity_seconds(job) == expected


def test_watchdog_hands_the_limit_to_the_codex_turn():
    class Agent:
        def run_conversation(self, *args, **kwargs):
            return {"final_response": "ok"}

        def get_activity_summary(self):
            return {"seconds_since_activity": 0.0}

    agent = Agent()
    scheduler._run_agent_with_watchdog(
        agent, "probe", {"schedule": {"kind": "every"}, "timeout_seconds": 1800},
        "probe", "probe", "probe", None)
    assert _codex_turn_timeout_kwargs(agent) == {"turn_timeout": 1800.0}


@pytest.mark.parametrize("value", [None, 0, -5, True, "600"])
def test_codex_turn_keeps_its_default_without_a_usable_limit(value):
    agent = types.SimpleNamespace(codex_app_server_turn_timeout=value)
    assert _codex_turn_timeout_kwargs(agent) == {}
