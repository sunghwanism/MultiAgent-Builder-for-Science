import json
import os
import re
import subprocess
from datetime import UTC, datetime, timedelta

import pytest

USAGE = "skills/review-usage/scripts/usage.py"
NOW = datetime.now(UTC)


def commit(workspace, days_ago):
    stamp = (NOW - timedelta(days=days_ago)).isoformat()
    env = {**os.environ, "GIT_COMMITTER_DATE": stamp, "GIT_AUTHOR_DATE": stamp}
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "add", "-A"], cwd=workspace.root, check=True)
    command = ["git", *identity, "commit", "-qm", "x"]
    subprocess.run(command, cwd=workspace.root, env=env, check=True)


def tool(name, **given):
    block = {"type": "tool_use", "name": name, "input": given}
    return {"type": "assistant", "message": {"content": [block]}}


class History:
    def __init__(self, workspace):
        self.workspace = workspace
        self.slug = re.sub(r"[^A-Za-z0-9]", "-", str(workspace.root.resolve()))
        self.count = 0

    def session(self, name, days_ago, *entries, below=""):
        lines = []
        for entry in [{"type": "user", "message": {"content": "hello"}}, *entries]:
            self.count += 1
            stamp = (NOW - timedelta(days=days_ago)).isoformat()
            lines.append(json.dumps({"uuid": str(self.count), "timestamp": stamp} | entry))
        file = f"home/.claude/projects/{self.slug}/{name}{below}.jsonl"
        self.workspace.write(file, "\n".join(lines))

    def report(self):
        done = self.workspace.run(USAGE, HOME=str(self.workspace.root / "home"))
        assert done.returncode == 0, done.stderr
        rows = [line.strip("| ").split(" | ") for line in done.stdout.splitlines()[4:]]
        return {(row[1], row[0]): row for row in rows}


@pytest.fixture
def used(workspace):
    for skill in ["lead", "craft", "measure", "submit"]:
        head = f"---\nname: {skill}\ndescription: example\n---\n"
        workspace.write(f"skills/{skill}/SKILL.md", head)
    workspace.write(".claude/agents/maker.md", "---\nname: maker\nskills: [craft]\n---\n")
    workspace.write(".claude/workflows/judge.js", "export const meta = {}\n")
    commit(workspace, 60)
    history = History(workspace)
    rule = str(workspace.root.resolve() / "rules/code.md")
    command = "<command-name>/judge</command-name>"
    history.session("s0", 40, tool("Skill", skill="lead"), tool("Agent", subagent_type="maker"))
    history.session("s1", 30, tool("Bash", command="uv run python skills/measure/scripts/bench.py"))
    history.session("s1", 30, tool("Skill", skill="measure"), below="/subagents/agent-1")
    history.session("s2", 20, {"type": "user", "message": {"content": command}})
    history.session(
        "s3", 10, {"type": "attachment", "attachment": {"type": "nested_memory", "path": rule}}
    )
    history.session("s4", 1, tool("Edit", file_path="skills/submit/SKILL.md"))
    return history


def test_every_way_of_using_a_guide_is_counted(used):
    report = used.report()
    assert report["skill", "lead"][3] == "1"
    assert report["agent", "maker"][3] == "1"
    assert report["skill", "craft"][3] == "1"
    assert report["skill", "measure"][3:5] == ["2", "1/5"]
    assert report["workflow", "judge"][3] == "1"
    assert report["rule", "code"][3] == "1"


def test_rules_are_counted_from_both_installed_locations(used):
    used.session(
        "installed",
        1,
        {
            "type": "attachment",
            "attachment": {
                "type": "nested_memory",
                "path": str(used.workspace.root / ".claude/rules/code.md"),
            },
        },
        tool("Read", file_path=".agents/rules/code.md"),
    )
    assert used.report()["rule", "code"][3:5] == ["3", "2/6"]


def test_editing_a_guide_is_not_using_it(used):
    assert used.report()["skill", "submit"][2:4] == ["unused", "0"]


def test_always_loaded_rules_are_not_called_unused(used):
    used.workspace.write("CLAUDE.md", "@rules/code.md\n")
    used.workspace.write("docs/changes/installed.json", '{"sources": ["rules/research.md"]}\n')
    assert used.report()["rule", "code"][2:5] == ["always loaded", "-", "-"]
    row = used.report()["rule", "research"]
    assert row[2] == "always loaded" and row[6] == row[7]


def test_recent_guides_are_not_judged(used):
    used.workspace.write("skills/fresh/SKILL.md", "---\nname: fresh\ndescription: new\n---\n")
    commit(used.workspace, 2)
    assert used.report()["skill", "fresh"][2] == "too new"


def test_a_guide_the_human_kept_is_not_raised_again(used):
    settings = used.workspace.root / "project.toml"
    settings.write_text(settings.read_text().replace("keep = []", 'keep = ["submit"]'))
    assert used.report()["skill", "submit"][2] == "kept by choice"


def test_a_short_history_condemns_nothing(workspace):
    commit(workspace, 60)
    history = History(workspace)
    history.session("only", 1)
    assert not [row for row in history.report().values() if row[2] in ("unused", "rare")]
