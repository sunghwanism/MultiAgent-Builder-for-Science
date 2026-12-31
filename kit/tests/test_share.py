import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[2]


def test_the_builder_shares_its_current_skills_and_rules():
    command = [sys.executable, "kit/share.py", "--check"]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout


def test_sharing_follows_the_claude_folder(workspace):
    assert workspace.run("kit/share.py", "--check").returncode == 1
    assert workspace.run("kit/share.py").returncode == 0
    shared = workspace.root / ".agents/skills"
    claude = workspace.root / ".claude/skills"
    assert {path.name for path in shared.iterdir()} == {path.name for path in claude.iterdir()}
    assert (shared / "run-team/SKILL.md").samefile(claude / "run-team/SKILL.md")
    assert "globs:" in (workspace.root / ".agents/rules/code.md").read_text()
    (claude / "run-team").unlink()
    assert workspace.run("kit/share.py").returncode == 0
    assert not (shared / "run-team").is_symlink()


def test_a_real_skill_folder_is_never_replaced(workspace):
    own = workspace.write(".agents/skills/mine/SKILL.md", "mine")
    done = workspace.run("kit/share.py")
    assert done.returncode == 1 and "mine" in done.stderr
    assert own.read_text() == "mine"
