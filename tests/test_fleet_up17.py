"""Finish only the same idle, detached Codex generation, with no remaining work."""
import hashlib
from pathlib import Path

import pytest

from _exit_terminal import ExitTerminal
from test_dashboard_exit_wrapper import _load_server


@pytest.mark.parametrize("change", [
    "none", "attached", "launch", "generation", "draft", "scratch", "not_quiet",
])
def test_finish_rechecks_the_current_launch_and_idle_composer(monkeypatch, tmp_path, change):
    server = _load_server()
    seat = "FixtureNewton"
    launch = "a" * 32
    revision = "b" * 64
    runtime = tmp_path / "stack/runtime"
    runtime.mkdir(parents=True)
    monkeypatch.setattr(server, "RUNTIME_DIR", str(runtime))
    monkeypatch.setenv("HOME", str(tmp_path))
    scratch = Path.home() / "Work/scratch"
    scratch.mkdir(parents=True)
    if change == "scratch":
        (scratch / "example" / seat).mkdir(parents=True)
    verifier = runtime.parent / "bin/agentstack-reap-idle-seats"
    verifier.parent.mkdir()
    verifier.write_text(
        '#!/bin/sh\n'
        'test "$*" = "--attribute FixtureNewton --finish-since 10 sample 12" || exit 1\n'
        + ('exit 1\n' if change == "not_quiet" else 'echo finish-quiet\n')
    )
    verifier.chmod(0o700)
    terminal = ExitTerminal(monkeypatch, server, seat)
    state = terminal.expand(terminal.key_state, 0, 2)
    digest = hashlib.sha256(state.encode()).hexdigest()
    if change == "generation":
        terminal.generation += 1
    if change == "draft":
        terminal.input = "pending"
    sessions = {seat: dict(session_id="$7", created=terminal.created, server_pid=terminal.pid,
                           codex_launch_id=launch)}
    monkeypatch.setattr(server, "tmux_state", lambda: sessions)
    monkeypatch.setattr(server, "lookup_agent", lambda name: dict(
        category="agent", program="codex", attached=change == "attached"))
    monkeypatch.setattr(server, "_agent_program", lambda name: "codex")
    monkeypatch.setattr(server, "_tmux_session_env",
                        lambda *args: "c" * 32 if change == "launch" else launch)
    monkeypatch.setattr(server, "_expected_action_launch",
                        lambda name, start, program: start == revision)
    monkeypatch.setattr(server, "_preserve_legacy_exit_identity", lambda name, admit: admit())
    result = server.do_exit(seat, expected_start=f"finish3:{revision}:{digest}:10:sample:12")
    submitted = any(row[-1] == "C-m" for row in terminal.mutations)
    assert submitted == (change == "none"), result
    assert result["ok"] == submitted
    if change in ("attached", "launch", "generation", "draft"):
        assert not terminal.mutations
    if change == "draft":
        assert terminal.input == "pending"
