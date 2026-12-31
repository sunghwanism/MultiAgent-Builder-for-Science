import json
import os
import re
import subprocess
import tomllib
from pathlib import Path

TEMPLATE = Path(__file__).parents[2]
SETTINGS = json.loads((TEMPLATE / ".claude/settings.json").read_text())


def after_edit(workspace, name):
    command = SETTINGS["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
    payload = json.dumps({"tool_input": {"file_path": str(workspace.root / name)}})
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(workspace.root)}
    return subprocess.run(
        command, shell=True, input=payload, env=env, capture_output=True, text=True
    )


def test_edit_hook_reports_only_the_edited_file(workspace):
    workspace.write("kit/old.py", "x = 1  # legacy\n")
    workspace.write("kit/fresh.py", "y = 2  # hack\n")
    workspace.write("src/clean.py", "z = 3\n")
    done = after_edit(workspace, "kit/fresh.py")
    assert done.returncode == 2
    assert "kit/fresh.py:1: comment" in done.stderr and "old.py" not in done.stderr
    assert after_edit(workspace, "src/clean.py").returncode == 0


def test_every_agent_uses_skills_that_exist():
    for file in (TEMPLATE / ".claude/agents").glob("*.md"):
        listed = re.search(r"^skills: \[(.+)\]$", file.read_text(), re.MULTILINE)
        for skill in listed[1].split(", "):
            assert (TEMPLATE / "skills" / skill / "SKILL.md").is_file(), (file.name, skill)


def test_consent_is_asked_for_everything_capture_requests_can_save():
    asked = " ".join(SETTINGS["permissions"]["ask"])
    for place in ["/skills/", "/rules/", "/docs/specs/", "memory/", "/.claude/"]:
        assert place in asked


def test_the_builder_loads_only_core_skills():
    parts = tomllib.loads((TEMPLATE / "skills/tailor-template/parts.toml").read_text())
    core = {name for name, part in parts.items() if f"skills/{name}" in part["paths"]}
    core = {name for name in core if parts[name]["layer"] == "core"}
    loaded = {folder.name for folder in (TEMPLATE / ".claude/skills").iterdir()}
    assert loaded == core | {"setup-project", "tailor-template"}
