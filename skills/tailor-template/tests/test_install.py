import json
import shutil
import subprocess
import tomllib

import pytest

SCRIPT = "multi-agent-builder/skills/tailor-template/scripts/install.py"
MINE = {"permissions": {"deny": ["Read(.env)"], "allow": ["Bash(ls *)"]}, "model": "opus"}


@pytest.fixture
def home(workspace, tmp_path_factory):
    root = tmp_path_factory.mktemp("project")
    shutil.copytree(workspace.root, root / "multi-agent-builder", symlinks=True)
    settings = root / "multi-agent-builder/project.toml"
    settings.write_text(settings.read_text().replace('root = "."', 'root = ".."'))
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    workspace.root = root
    workspace.write("CLAUDE.md", "# Mine\n\nUse tabs.\n")
    workspace.write(".claude/settings.json", json.dumps(MINE))
    return workspace


def apply(home, *keep):
    done = home.run(SCRIPT, "apply", *(["--keep", *keep] if keep else []))
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_plan_writes_nothing(home):
    before = sorted(home.root.rglob("*"))
    assert "create AGENTS.md" in home.run(SCRIPT, "plan", "--keep", "slurm-ops").stdout
    assert [p for p in home.root.rglob("*") if "__pycache__" not in str(p)] and before
    assert not (home.root / "AGENTS.md").exists()


def test_install_keeps_what_the_human_wrote(home):
    apply(home, "slurm-ops")
    assert (home.root / "CLAUDE.md").read_text().startswith("# Mine\n\nUse tabs.\n")
    assert "@AGENTS.md" in (home.root / "CLAUDE.md").read_text()
    settings = json.loads((home.root / ".claude/settings.json").read_text())
    assert settings["model"] == "opus" and settings["permissions"]["allow"] == ["Bash(ls *)"]
    assert settings["permissions"]["deny"].count("Read(.env)") == 1
    assert "Bash(sbatch *)" in settings["permissions"]["deny"]


def test_installed_skill_points_at_the_builder(home):
    apply(home, "slurm-ops", "capture-requests")
    text = (home.root / ".claude/skills/slurm-ops/SKILL.md").read_text()
    assert "`multi-agent-builder/skills/slurm-ops/scripts/`" in text
    text = (home.root / ".claude/skills/capture-requests/SKILL.md").read_text()
    assert "`multi-agent-builder/docs/custom/INDEX.md`" in text
    assert (home.root / "docs/themes/_template.md").is_file()


def test_second_install_changes_nothing(home):
    apply(home, "slurm-ops")
    assert "wrote 0 files" in apply(home)
    assert home.run(SCRIPT, "status").returncode == 0


def test_hand_edited_copy_stops_the_install(home):
    apply(home, "slurm-ops")
    file = home.root / ".claude/skills/slurm-ops/SKILL.md"
    file.write_text(file.read_text() + "mine\n")
    done = home.run(SCRIPT, "apply", "--keep", "cuda-opt")
    assert done.returncode == 1 and "edited since it was installed" in done.stdout
    assert file.read_text().endswith("mine\n")
    assert not (home.root / ".claude/skills/cuda-opt").exists()


def test_foreign_file_stops_the_install(home):
    home.write(".claude/skills/slurm-ops/SKILL.md", "theirs\n")
    done = home.run(SCRIPT, "apply", "--keep", "slurm-ops")
    assert done.returncode == 1 and "not written by the builder" in done.stdout
    assert not (home.root / "AGENTS.md").exists()


def test_dropped_part_leaves_only_what_was_there(home):
    apply(home, "slurm-ops", "research-style")
    apply(home, "cuda-opt")
    assert not (home.root / ".claude/skills/slurm-ops/SKILL.md").exists()
    settings = json.loads((home.root / ".claude/settings.json").read_text())
    assert "outputStyle" not in settings and settings["model"] == "opus"


def test_installed_hook_checks_project_code(home):
    apply(home, "python-rules")
    settings = json.loads((home.root / ".claude/settings.json").read_text())
    command = settings["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
    assert "--project multi-agent-builder" in command
    file = home.write("src/fresh.py", "def fit(lr=0.1): return lr\n")
    payload = json.dumps({"tool_input": {"file_path": str(file)}})
    done = subprocess.run(
        [shutil.which("python3"), "multi-agent-builder/rules/check.py", "--hook"],
        cwd=home.root,
        input=payload,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 2 and "src/fresh.py:1: lr is hardcoded" in done.stderr


def configure(home, kinds):
    path = home.root / "multi-agent-builder/project.toml"
    contents = path.read_text()
    start = contents.index("clis = ")
    end = contents.index("\n", start)
    path.write_text(contents[:start] + "clis = " + json.dumps(kinds) + contents[end:])


def test_all_cli_outputs_and_shared_config(home):
    configure(home, ["claude", "codex", "agy"])
    original = b'[features]\r\nomit_skill_descriptions = false\r\n\r\n[profiles."my settings"]\r\n'
    config = home.write(".codex/config.toml", "")
    config.write_bytes(original)
    home.write(
        "multi-agent-builder/.mcp.json",
        '{"mcpServers":{"test":{"type":"stdio","command":"/usr/bin/false","args":[]}}}',
    )
    apply(home, "orchestrator", "python-rules", "assign-model")
    assert (home.root / "AGENTS.md").read_text().count("### Skills") == 0
    assert (home.root / ".agents/skills/orchestrator/SKILL.md").is_file()
    role = tomllib.loads((home.root / ".codex/agents/reviewer.toml").read_text())
    assert role["model"] == "gpt-6.2-sol" and role["model_reasoning_effort"] == "high"
    assert ".agents/skills/model-review/SKILL.md" in role["developer_instructions"]
    agy_agent = (home.root / ".agents/agents/reviewer.md").read_text()
    assert 'model: "pro"' in agy_agent and "//.agents/skills/model-review" in agy_agent
    assert "trigger: glob" in (home.root / ".agents/rules/code.md").read_text()
    mcp = json.loads((home.root / ".agents/mcp_config.json").read_text())
    assert mcp["mcpServers"]["test"]["command"] == "/usr/bin/false"
    for name, hook in [
        ("claude", json.loads((home.root / ".claude/settings.json").read_text())["hooks"]),
        ("codex", json.loads((home.root / ".codex/hooks.json").read_text())["hooks"]),
        ("agy", json.loads((home.root / ".agents/hooks.json").read_text())["agent-builder"]),
    ]:
        stop = hook["Stop"][0]
        handler = stop if name == "agy" else stop["hooks"][0]
        assert handler["command"].endswith(f"rules/check.py --stop-{name}")
    assert original in config.read_bytes()
    codex_cfg = tomllib.loads(config.read_text())
    assert (
        codex_cfg["permissions"]["agent-builder-workspace"]["filesystem"][":workspace_roots"][
            ".env"
        ]
        == "deny"
    )
    assert codex_cfg["mcp_servers"]["test"] == {"command": "/usr/bin/false", "args": []}
    assert "wrote 0 files" in apply(home)
    configure(home, ["claude"])
    apply(home)
    assert not (home.root / ".agents/skills/orchestrator/SKILL.md").exists()
    assert config.read_bytes() == original
    assert not (home.root / ".agents/hooks.json").exists()


def test_multiple_file_hook_and_agy_feedback(home):
    directory = home.root / "src"
    home.write("src/first.py", "def fit(lr=0.1): return lr\n")
    home.write("src/other file.py", "def fit(lr=0.2): return lr\n")
    given = {
        "tool_name": "apply_patch",
        "cwd": str(directory),
        "tool_input": {"command": "*** Update File: first.py\n*** Add File: other file.py"},
    }
    command = [shutil.which("python3"), "multi-agent-builder/rules/check.py", "--hook"]
    done = subprocess.run(
        command, cwd=home.root, input=json.dumps(given), capture_output=True, text=True
    )
    assert done.returncode == 0
    context = json.loads(done.stdout)["hookSpecificOutput"]
    assert context["hookEventName"] == "PostToolUse"
    assert "src/first.py:1" in context["additionalContext"]
    assert "src/other file.py:1" in context["additionalContext"]
    given = {"cwd": str(directory), "toolCall": {"name": "edit_file", "args": {"Path": "first.py"}}}
    done = subprocess.run(
        command, cwd=home.root, input=json.dumps(given), capture_output=True, text=True
    )
    assert "src/first.py:1" in json.loads(done.stdout)["overwriteResult"]


def test_human_json_whitespace_survives_managed_options(home):
    initial = b'{  "model" : "opus" ,\r\n"outputStyle" : "mine"   }\r\n'
    settings = home.root / ".claude/settings.json"
    settings.write_bytes(initial)
    apply(home, "slurm-ops", "research-style")
    installed = settings.read_bytes()
    assert installed.startswith(initial.partition(b"}")[0])
    assert installed.endswith(b"}\r\n")
    assert json.loads(installed)["outputStyle"] == "mine"


def test_agy_policy_guard_matches_file_and_command(home):
    command = [shutil.which("python3"), "multi-agent-builder/rules/check.py", "--guard"]
    payloads = [
        {"name": "run_command", "args": {"CommandLine": "echo ok && sbatch job.sh"}},
        {"name": "read_file", "args": {"Path": ".env"}},
        {"name": "edit_file", "args": {"Path": "multi-agent-builder/intent/intent.toml"}},
    ]
    decisions = []
    for payload in payloads:
        result = subprocess.run(
            command,
            cwd=home.root,
            input=json.dumps({"toolCall": payload}),
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        decisions.append(json.loads(result.stdout)["decision"])
    assert decisions == ["deny", "deny", "ask"]


def test_code_that_was_there_before_is_left_alone(home):
    file = home.write("src/old.py", "def fit(lr=0.1): return lr\ny = 2\n")
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "add", "src"], cwd=home.root, check=True)
    subprocess.run(["git", *identity, "commit", "-qm", "old"], cwd=home.root, check=True)
    apply(home, "python-rules")
    check = "multi-agent-builder/rules/check.py"
    assert home.run(check).stdout == "rules: clean\n"
    file.write_text("def fit(lr=0.1): return lr\ndef tune(lr=0.2): return lr\n")
    assert home.run(check).stdout.startswith("src/old.py:2: lr is hardcoded")
    assert "src/old.py:1:" not in home.run(check).stdout


@pytest.mark.parametrize("kind", ["existing", "broken", "parent"])
def test_install_refuses_symlink_destinations_before_writing(home, kind):
    outside = home.root.parent / f"{home.root.name}-outside"
    outside.mkdir()
    dest = home.root / ".claude/skills/slurm-ops/SKILL.md"
    target = outside / "outside.md"
    if kind == "parent":
        dest.parent.parent.symlink_to(outside, target_is_directory=True)
        target = outside / "slurm-ops/SKILL.md"
    else:
        if kind == "existing":
            dest = home.root / "AGENTS.md"
            target.write_text("# A human's instructions\n")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.symlink_to(target)
    original = target.read_bytes() if target.exists() else None
    result = home.run(SCRIPT, "apply", "--keep", "slurm-ops")
    assert result.returncode == 1 and "symlink" in result.stderr + result.stdout
    assert dest.relative_to(home.root).as_posix() in result.stderr + result.stdout
    assert (target.read_bytes() if target.exists() else None) == original
    assert not (home.root / ".claude/skills/slurm-ops/SKILL.md").exists()


def test_install_refuses_foreign_empty_files(home):
    name = ".claude/skills/slurm-ops/SKILL.md"
    file = home.write(name, "")
    result = home.run(SCRIPT, "apply", "--keep", "slurm-ops")
    assert result.returncode == 1 and name in result.stdout + result.stderr
    assert file.read_bytes() == b""
    assert not (home.root / "AGENTS.md").exists()


def test_modified_managed_block_stops_the_install(home):
    apply(home, "slurm-ops")
    file = home.root / "AGENTS.md"
    changed = file.read_text().replace("## Agent team", "## Manually edited agent team", 1)
    file.write_text(changed)
    result = home.run(SCRIPT, "apply", "--keep", "cuda-opt")
    assert result.returncode == 1 and "AGENTS.md" in result.stdout + result.stderr
    assert file.read_text() == changed
    assert not (home.root / ".claude/skills/cuda-opt/SKILL.md").exists()


@pytest.mark.parametrize("fence", ["```", "~~~~"])
def test_fenced_markers_are_literal_markdown(home, fence):
    example = (
        f"{fence}markdown\n<!-- agent-builder:start -->\n"
        f"example\n<!-- agent-builder:end -->\n{fence}\n"
    )
    file = home.write("AGENTS.md", example)
    apply(home, "slurm-ops")
    text = file.read_text()
    assert text.startswith(example)
    assert "## Agent team" in text and home.run(SCRIPT, "status").returncode == 0


def test_legacy_blocks_get_a_digest_on_reinstall(home):
    apply(home, "slurm-ops")
    path = home.root / "multi-agent-builder/docs/changes/installed.json"
    old = json.loads(path.read_text())
    old.pop("block_digests", None)
    path.write_text(json.dumps(old))
    apply(home)
    assert len(json.loads(path.read_text())["block_digests"]["AGENTS.md"]) == 64


def test_an_empty_gitignore_does_not_block_the_install(home):
    home.write(".gitignore", "")
    apply(home, "slurm-ops")
    assert "multi-agent-builder/" in (home.root / ".gitignore").read_text()
