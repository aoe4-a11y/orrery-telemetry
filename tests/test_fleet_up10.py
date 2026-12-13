"""Fleet fixes carried from the running install onto 2026.12.10 (ORRERY-UP-10).

One check per carried fix: DV-97 supervisor-notice exit wiring and the quiet
composer wait, the SIGTERM deferral around a notice erase, DV-59 kept absent
signals in the watcher, and the git-guard native seat environment.
"""
from __future__ import annotations

import json
import os
import re
import runpy
import signal
import subprocess
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "bin" / "lib"


def _fn(module: str, name: str):
    return runpy.run_path(str(LIB / module))[name]


# --- GIT-GUARD-ROLLOUT: native seats do not inherit a parent's git guard -------

def test_native_seat_environment_drops_parent_git_guard(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    guard = tmp_path / ".agentstack" / "bin" / "git-guard"
    rollout = tmp_path / ".agentstack" / "bin" / "git-guard-rollout"
    monkeypatch.setenv("PATH", os.pathsep.join([str(guard), "/usr/bin", str(rollout), "/bin"]))
    monkeypatch.setenv("ZDOTDIR", str(guard) + "/zsh")
    monkeypatch.setenv("_AGENTSTACK_GIT_GUARD_ZDOTDIR", "/original/zdotdir")
    monkeypatch.setenv("BASH_ENV", str(rollout) + "/bash-env")
    monkeypatch.delenv("_AGENTSTACK_GIT_GUARD_BASH_ENV", raising=False)
    monkeypatch.setenv("AGENTSTACK_CODEX_GIT_GUARD_TRIAL", "1")
    env = _fn("runtime_delivery.py", "native_seat_environment")()
    assert env["PATH"].split(os.pathsep) == ["/usr/bin", "/bin"]
    assert env["ZDOTDIR"] == "/original/zdotdir"
    assert "BASH_ENV" not in env
    assert "_AGENTSTACK_GIT_GUARD_ZDOTDIR" not in env
    assert "AGENTSTACK_CODEX_GIT_GUARD_TRIAL" not in env


def test_native_seat_environment_keeps_unrelated_shell_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("ZDOTDIR", "/somewhere/else")
    env = _fn("runtime_delivery.py", "native_seat_environment")()
    assert env["PATH"] == "/usr/bin:/bin" and env["ZDOTDIR"] == "/somewhere/else"


# --- DV-97: SIGTERM waits for a notice erase to finish ------------------------

def test_notice_erase_defers_termination_and_restores_handler():
    defer = _fn("runtime_tmux_consumer.py", "_defer_notice_termination")
    before = signal.getsignal(signal.SIGTERM)
    with defer() as requested:
        assert requested() is False
        os.kill(os.getpid(), signal.SIGTERM)
        assert requested() is True
    assert signal.getsignal(signal.SIGTERM) == before


# --- DV-97: /exit erases an owned supervisor notice under the pane lock --------

def _exit_with_fake_submission(**kwargs):
    submit_exit = _fn("runtime_tmux.py", "submit_terminal_exit")
    seen = {}

    def submit(command, admit, pane, text, **options):
        seen.update(options, text=text)
        options["on_wait"]("agent_working")
        return "refused"

    fake = {"submit": submit, "capture": lambda *a, **k: None, "POLL": 0.01,
            "owned_supervisor_notice": lambda *a, **k: "", "restore_supervisor_caret": lambda *a, **k: None,
            "wait_for_quiet_input": lambda *a, **k: True, "KEY_REFUSED": "refused", "SGR": re.compile("x")}
    modules = {"pane_submission": fake, "terminal_state": {"current_modal_activity": lambda plain: None}}
    submit_exit.__globals__["module_api"] = modules.__getitem__
    message, interrupted = submit_exit(lambda *a, **k: None, lambda: True, "%1", **kwargs)
    return seen, message, interrupted


def test_exit_passes_supervisor_notice_recovery_to_the_submission_protocol(tmp_path):
    seen, message, interrupted = _exit_with_fake_submission(
        seat="FixtureNewton", supervisor_state=tmp_path / "supervisor-state.json",
        before_exit=lambda: True, on_submit_key=lambda allowed: True)
    assert seen["text"] == "/exit"
    for key in ("discard_supervisor_notice", "before_paste", "before_notice_erase",
                "restore_notice_caret", "discard_command", "before_submit_key"):
        assert callable(seen[key]), key
    assert seen["allow_matching_draft"] is False and seen["discard_unsubmitted"] is True
    assert seen["before_submit"]() is True
    assert message.startswith("The agent is working") and interrupted is False


def test_codex_exit_never_sends_an_interrupt_key():
    seen, _message, interrupted = _exit_with_fake_submission(interrupt_key="C-c", codex_seat=True)
    assert interrupted is False and "before_submit_key" in seen


# --- DV-97: a Codex composer must stay idle and unchanged for three seconds ----

def _view(**overrides):
    base = dict(identity="pane", editor="codex", draft="", supervisor_draft_rows=(),
                supervisor_trailing_newline=False, waiting=False, selected=False, redrawing=False,
                scrolled=False, draft_continues=False, bottom_clipped=False, codex_queue_hint=False,
                running=False)
    base.update(overrides)
    return SimpleNamespace(**base)


def _quiet(samples):
    wait = _fn("pane_submission.py", "wait_for_quiet_input")
    clock = {"now": 0.0}
    wait.__globals__["time"] = SimpleNamespace(
        monotonic=lambda: clock["now"], sleep=lambda s: clock.__setitem__("now", clock["now"] + 0.5))
    feed = iter(samples)
    return wait(lambda: next(feed), _view())


def test_quiet_input_accepts_three_idle_seconds():
    assert _quiet([(_view(), ("row",), False)] * 20) is True


def test_quiet_input_refuses_a_working_or_changed_composer():
    assert _quiet([(_view(), ("row",), True)] * 20) is False
    assert _quiet([(_view(), ("row",), False), (_view(draft="typed"), ("row",), False)] * 10) is False


# --- DV-59: the watcher keeps an absent seat's signal and revives it later -----

def _state_should_attempt():
    script = (ROOT / "hooks" / "watch_agent_mail_signals.sh").read_text(encoding="utf-8")
    match = re.search(r"^state_should_attempt\(\) \{\n.*?^\}\n", script, re.S | re.M)
    assert match, "state_should_attempt not found"
    return match.group(0)


def _attempt(tmp_path, entry, *extra):
    state = tmp_path / "notify-state.json"
    state.write_text(json.dumps({"FixtureNewton:41": entry} if entry else {}), encoding="utf-8")
    program = _state_should_attempt() + 'state_should_attempt FixtureNewton 41 "$@"\n'
    result = subprocess.run(["/bin/bash", "-c", program, "fixture", *extra],
                            env=dict(os.environ, STATE_FILE=str(state), RETRY_COOLDOWN="30"),
                            capture_output=True, text=True, timeout=15)
    return result.returncode, result.stdout.strip()


def test_terminal_absence_is_reported_only_when_asked(tmp_path):
    absent = {"last_result": "session_not_found", "terminal": True, "last_attempt_epoch": 0}
    assert _attempt(tmp_path, absent, "", "report-absence") == (0, "terminal-absence")
    assert _attempt(tmp_path, absent) == (0, "")


def test_success_and_cooldown_still_block_a_second_delivery(tmp_path):
    assert _attempt(tmp_path, {"last_result": "success"})[0] == 1
    import time
    recent = {"last_result": "inject_failed", "last_attempt_epoch": int(time.time())}
    assert _attempt(tmp_path, recent)[0] == 1
    assert _attempt(tmp_path, None)[0] == 0
