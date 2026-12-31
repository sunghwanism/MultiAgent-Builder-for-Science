import json

SCRIPT = "skills/run-team/scripts/team.py"
FAKE = """#!/bin/sh
echo "$@" >> "$LOG"
case "$1 $2" in
  "pane layout") echo '{"result":{"layout":{"panes":[{"pane_id":"w1:p1","rect":{"width":200}}]}}}';;
  "pane split") echo '{"result":{"pane":{"pane_id":"w1:p2"}}}';;
  "agent prompt") echo '{"result":{"agent_status":"idle"}}';;
  "agent list") echo '{"result":{"agents":['
    echo '{"name":"porter","agent_status":"blocked","pane_id":"w1:p3"}]}}';;
esac
"""


def herdr(workspace, *args):
    workspace.write("fake_bin/herdr", FAKE).chmod(0o755)
    log = workspace.root / "calls.log"
    env = {"HERDR_ENV": "1", "HERDR_PANE_ID": "w1:p1", "LOG": str(log)}
    done = workspace.run(SCRIPT, *args, **env)
    return done, log.read_text() if log.exists() else ""


def test_start_uses_the_model_of_the_role(workspace):
    done, calls = herdr(workspace, "start", "porter")
    assert done.returncode == 0, done.stderr
    assert "--direction right" in calls and f"--cwd {workspace.root}" in calls
    assert "agent start porter --kind codex --pane w1:p2" in calls
    assert "--model gpt-6.2-sol -c model_reasoning_effort=medium" in calls


def test_fallback_replaces_the_agent(workspace):
    _, calls = herdr(workspace, "start", "researcher", "--fallback")
    assert "agent start researcher-fallback --kind codex" in calls
    assert "model_reasoning_effort=low" in calls
    assert "has no fallback" in herdr(workspace, "start", "porter", "--fallback")[0].stderr


def test_missing_task_is_not_sent(workspace):
    done, calls = herdr(workspace, "send", "porter", "none.md")
    assert "no task file" in done.stderr and "prompt" not in calls


def test_status_shows_blocked_and_absent_members(workspace):
    done, _ = herdr(workspace, "status")
    assert "porter: blocked in w1:p3" in done.stdout
    assert "researcher: not running" in done.stdout


def test_outside_herdr_nothing_runs(workspace):
    done = workspace.run(SCRIPT, "status", HERDR_ENV="0")
    assert "not inside herdr" in done.stderr
    assert json.dumps(done.stdout) == '""'
