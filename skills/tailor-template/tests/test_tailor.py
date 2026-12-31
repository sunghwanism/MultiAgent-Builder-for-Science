import subprocess
import tomllib
from pathlib import Path

import pytest

TEMPLATE = Path(__file__).parents[3]
SCRIPT = "skills/tailor-template/scripts/tailor.py"
ALWAYS_KEPT = {
    ".claude/agents/tailor.md",
    "rules/documents.md",
    "skills/setup-project",
    "skills/tailor-template",
}
PARTS = tomllib.loads((TEMPLATE / "skills/tailor-template/parts.toml").read_text())
WHOLE = all((TEMPLATE / path).exists() for part in PARTS.values() for path in part["paths"])
pytestmark = pytest.mark.skipif(not WHOLE, reason="this template is already tailored")


def commit(workspace):
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "add", "-A"], cwd=workspace.root, check=True)
    subprocess.run(["git", *identity, "commit", "-qm", "template"], cwd=workspace.root, check=True)


def test_every_part_on_disk_can_be_chosen():
    listed = {path for part in PARTS.values() for path in part["paths"]}
    found = {f"skills/{file.parent.name}" for file in (TEMPLATE / "skills").glob("*/SKILL.md")}
    for pattern in [
        ".claude/agents/*.md",
        ".claude/workflows/*.js",
        ".claude/output-styles/*.md",
        "rules/*.md",
    ]:
        found |= {str(file.relative_to(TEMPLATE)) for file in TEMPLATE.glob(pattern)}
    assert found - listed == ALWAYS_KEPT
    assert {need for part in PARTS.values() for need in part.get("needs", [])} <= PARTS.keys()


def test_core_never_needs_research():
    layers = {name: part["layer"] for name, part in PARTS.items()}
    assert set(layers.values()) == {"core", "research"}
    for name, part in PARTS.items():
        if layers[name] == "core":
            assert {layers[need] for need in part.get("needs", [])} <= {"core"}, name


def test_plan_adds_needs_and_changes_nothing(workspace):
    commit(workspace)
    done = workspace.run(SCRIPT, "plan", "--keep", "amd-rocm")
    kept, deleted = done.stdout.split("DELETE\n", 1)
    assert "cuda-opt (needed by amd-rocm)" in kept
    assert "hypothesis-log (needed by cuda-opt)" in kept
    assert "slurm-ops" in deleted and "project.toml#slurm" in deleted
    assert "kit/case.py" not in deleted
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=workspace.root, capture_output=True, text=True
    )
    assert status.stdout == ""


def test_apply_removes_parts_and_their_settings(workspace):
    commit(workspace)
    done = workspace.run(SCRIPT, "apply", "--keep", "cuda-opt")
    assert done.returncode == 0, done.stderr
    skills = {folder.name for folder in (workspace.root / "skills").iterdir()}
    assert skills == {"cuda-opt", "hypothesis-log", "setup-project", "tailor-template"}
    settings = tomllib.loads((workspace.root / "project.toml").read_text())
    assert not {"slurm", "rocm", "splits", "gate"} & settings.keys()
    assert settings["rules"]["max_skill_lines"] == 45
    assert (workspace.root / "kit/numerics.py").exists()
    assert "AGENTS.md" in done.stdout
    assert workspace.run(SCRIPT, "check").returncode == 1
    assert workspace.run("rules/check.py").stdout == "rules: clean\n"


def test_uncommitted_work_is_never_deleted(workspace):
    commit(workspace)
    workspace.write("skills/slurm-ops/scripts/mine.py", "x = 1\n")
    done = workspace.run(SCRIPT, "apply", "--keep", "cuda-opt")
    assert "commit these first" in done.stderr and "mine.py" in done.stderr
    assert (workspace.root / "skills/amd-rocm/SKILL.md").exists()


def test_copy_leaves_the_template_whole(workspace, tmp_path_factory):
    target = tmp_path_factory.mktemp("copies") / "small"
    done = workspace.run(SCRIPT, "apply", "--keep", "compact-docs", "--to", target)
    assert done.returncode == 0, done.stderr
    assert (workspace.root / "skills/cuda-opt/SKILL.md").exists()
    assert not (target / "skills/cuda-opt").exists()
    assert (target / ".claude/skills/compact-docs/SKILL.md").is_file()
    inside = workspace.run(SCRIPT, "apply", "--keep", "cuda-opt", "--to", workspace.root / "x")
    assert "outside this repository" in inside.stderr


def test_drop_removes_one_part_unless_another_needs_it(workspace):
    commit(workspace)
    held = workspace.run(SCRIPT, "apply", "--drop", "cuda-opt")
    assert "cuda-opt is needed by amd-rocm" in held.stderr
    assert (workspace.root / "skills/cuda-opt").exists()
    assert workspace.run(SCRIPT, "apply", "--drop", "slurm-ops").returncode == 0
    assert not (workspace.root / "skills/slurm-ops").exists()
    assert (workspace.root / "skills/cuda-opt").exists()


def test_unknown_part_is_refused(workspace):
    assert "unknown parts: cuda" in workspace.run(SCRIPT, "plan", "--keep", "cuda").stderr
