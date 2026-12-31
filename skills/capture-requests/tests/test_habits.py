import json
import re

import pytest

HABITS = "skills/capture-requests/scripts/habits.py"


def bash(command):
    block = {"type": "tool_use", "name": "Bash", "input": {"command": command}}
    return {"type": "assistant", "message": {"content": [block]}}


def said(text):
    return {"type": "user", "message": {"content": [{"type": "text", "text": text}]}}


@pytest.fixture
def lived_in(workspace):
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(workspace.root.resolve()))
    agents = workspace.root.resolve() / "AGENTS.md"
    opened = f"<ide_opened_file>The user opened the file {agents} in the IDE."
    release = "uv run ruff check . && uv run pytest -q; git push origin main | tail -3"
    script = (
        "cat > x.py <<'E'\nterraform apply\nE\nls -la\nfor f in a b; do echo $f; mypy src; done"
    )
    for session in ["aaaaaaaa", "bbbbbbbb", "cccccccc"]:
        lines = [bash(release), bash(script), said(opened)]
        text = "\n".join(map(json.dumps, lines))
        workspace.write(f"home/.claude/projects/{slug}/{session}.jsonl", text)
    return workspace


def note(workspace, *seen, what="ruff, tests and push run together", name="ship"):
    options = ["--what", what, "--skill", "run them in one step", "--seen", *seen]
    return workspace.run(HABITS, "note", name, *options)


def test_unspoken_patterns_are_found(lived_in):
    found = lived_in.run(HABITS, "find", HOME=str(lived_in.root / "home")).stdout
    assert "3 times in 3 sessions: ruff check -> pytest -> git push" in found
    assert "3 times in 3 sessions: AGENTS.md" in found
    assert "terraform" not in found and " ls" not in found
    assert "3 times in 3 sessions: mypy src" in found
    assert "done" not in found and "for f" not in found


def test_a_habit_is_recommended_once_it_repeats_across_sessions(workspace):
    note(workspace, "aaaaaaaa#1", "aaaaaaaa#5", "aaaaaaaa#9")
    assert workspace.run(HABITS, "due").stdout == ""
    note(workspace, "aaaaaaaa#1", "bbbbbbbb#2")
    assert workspace.run(HABITS, "due").stdout.startswith("ship: 4 times in 2 sessions")
    index = (workspace.root / "docs/custom/INDEX.md").read_text()
    assert "| [ship](ship.md) | observed | 4 |" in index


@pytest.mark.parametrize("status", ["skill", "declined"])
def test_an_answered_habit_is_not_recommended_again(workspace, status):
    seen = ["aaaaaaaa#1", "bbbbbbbb#2", "cccccccc#3"]
    note(workspace, *seen)
    workspace.run(HABITS, "mark", "ship", "--status", status)
    note(workspace, *seen, "dddddddd#4")
    assert workspace.run(HABITS, "due").stdout == ""
    assert f'status: "{status}"' in (workspace.root / "docs/custom/ship.md").read_text()


def test_notes_hide_secrets_and_need_evidence(workspace):
    note(workspace, "aaaaaaaa#1", what="logs in with sk-" + "a" * 20)
    assert "sk-aaa" not in (workspace.root / "docs/custom/ship.md").read_text()
    assert "session#turn" in note(workspace, "often", name="vague").stderr
    assert not (workspace.root / "docs/custom/vague.md").exists()


def test_a_resumed_session_is_not_counted_twice(workspace):
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(workspace.root.resolve()))
    lines = [json.dumps(bash("mypy src") | {"uuid": str(number)}) for number in range(3)]
    for session in ["aaaaaaaa", "bbbbbbbb"]:
        workspace.write(f"home/.claude/projects/{slug}/{session}.jsonl", "\n".join(lines))
    found = workspace.run(HABITS, "find", HOME=str(workspace.root / "home")).stdout
    assert "3 times in 1 sessions: mypy src" in found
