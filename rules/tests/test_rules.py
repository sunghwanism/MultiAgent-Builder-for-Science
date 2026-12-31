import json
import subprocess
import sys
import tomllib

import pytest

CHECK = "rules/check.py"
LOG = "skills/hypothesis-log/scripts/hypothesis.py"
BAD = {
    "kit/a.py": ("x = 1  # quick hack\n", "comment"),
    "kit/b.py": ('"""About."""\n', "docstring"),
    "src/c.py": ("def fit(lr=0.1):\n    return lr\n", "lr is hardcoded"),
    "src/d.py": ("import torch\ny = torch.nan_to_num(x)\n", "where the NaN starts"),
    "src/e.py": ("try:\n    f()\nexcept Exception:\n    pass\n", "broad except"),
    "src/f.py": ("m.load_state_dict(s, strict=False)\n", "hides missing weights"),
    "src/g.py": ("from torch import nn\nclass Net(nn.Module):\n    pass\n", "live in src/models"),
    "src/h.py": ("from eval.metrics import score\n", "stay out of training"),
    "src/i.py": ("from data import split_eval_only\n", "stay out of training"),
    "src/j.py": ("from kernels.cuda.attn import fast\n", "vendor kernel"),
    "src/train_v2_final.py": ("x = 1\n", "copied file"),
    "src/k.py": ("import time\nt = time.time()\n", "hand-made timing"),
    "tests/test_l.py": ("def test_l():\n    assert o.shape == o.shape\n", "never fail"),
    "tests/test_m.py": ("def test_m():\n    run()\n", "checks nothing"),
}
GOOD = {
    "src/models/net.py": "from torch import nn\n\n\nclass Net(nn.Module):\n    pass\n",
    "src/link.py": "# https://arxiv.org/abs/1706.03762\nx = '# not a comment'\n",
    "src/fit.py": "def fit(config):\n    return step(lr=config.lr)\n",
    "eval/score.py": "from eval.metrics import score\n",
    "kernels/attention.py": "from kernels.cuda.attn import fast\n",
}


@pytest.mark.parametrize("path", BAD)
def test_shortcut_is_rejected(workspace, path):
    source, message = BAD[path]
    workspace.write(path, source)
    done = workspace.run(CHECK)
    assert done.returncode == 1
    assert [line.split(":")[0] for line in done.stdout.splitlines()] == [path], done.stdout
    assert message in done.stdout


def test_intended_ways_are_accepted(workspace):
    for path, source in GOOD.items():
        workspace.write(path, source)
    assert workspace.run(CHECK).stdout == "rules: clean\n"


def test_doctor_is_ready_once_filled(workspace):
    assert workspace.run("kit/doctor.py").stdout == "commands.test: passed\nready\n"


@pytest.mark.parametrize("clis", [("claude",), ("codex",), ("claude", "codex"), ("agy", "codex")])
def test_doctor_team_draft_uses_only_chosen_clis(workspace, clis):
    before = (workspace.root / "team.toml").read_bytes()
    done = workspace.run("kit/doctor.py", "--team", *clis)
    assert done.returncode == 0, done.stderr
    team = tomllib.loads(done.stdout)
    assert team["lead"] in clis
    assert all(agent["kind"] in clis for agent in team["agents"].values())
    researcher = team["agents"]["researcher"]
    assert researcher["fallback"]["kind"] in clis
    assert researcher["fallback"]["model"] != researcher["model"] or (
        researcher["fallback"]["kind"] != researcher["kind"]
    )
    assert (workspace.root / "team.toml").read_bytes() == before


@pytest.mark.parametrize(
    ("cli", "flag", "decision"),
    [
        ("claude", "stop_hook_active", "block"),
        ("codex", "stop_hook_active", "block"),
        ("agy", "continuationActive", "continue"),
    ],
)
def test_stop_checks_shell_edits_and_sends_findings_once(workspace, cli, flag, decision):
    root = workspace.root
    git = ["git", "-C", str(root)]
    workspace.write("src/legacy.py", "def fit(lr=0.1): return lr\n")
    assert workspace.run(LOG, "index").returncode == 0
    run = subprocess.run
    run([*git, "add", "-A"], check=True)
    run(
        [*git, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "fixture"],
        check=True,
    )

    def stop(**payload):
        return run(
            [sys.executable, CHECK, f"--stop-{cli}"],
            cwd=root,
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    assert not stop()
    workspace.write("src/path with spaces.py", "def fit(lr=0.1): return lr\n")
    protected = workspace.write("intent/intent.toml", 'goal = "shell edit"\n')
    workspace.write("runs/reports/H001/model.json", "handmade\n")
    run([*git, "add", "intent/intent.toml"], check=True)
    result = json.loads(stop())
    assert result["decision"] == decision
    reason = result["reason"]
    fixes, notices = reason.split("Tell the human about these and do not edit them:")
    assert fixes.startswith("Fix these if you changed them in this turn:")
    assert "src/path with spaces.py:1" in fixes and "src/legacy.py" not in reason
    assert "runs/reports/H001/model.json: report digest missing or mismatched" in fixes
    assert "intent/intent.toml" in notices and "intent/intent.toml" not in fixes
    assert reason.splitlines()[-1] == (
        "Then give your complete previous answer again with the points added. "
        "The human may see only the last message."
    )
    assert protected.read_text() == 'goal = "shell edit"\n'
    assert not stop(**{flag: True})
    assert not stop()
    protected.write_text('goal = "second shell edit"\n')
    again = json.loads(stop())["reason"]
    assert "intent/intent.toml" in again and "path with spaces" not in again


def test_stop_detects_committed_protected_edits_after_migrating_old_state(workspace):
    git = ["git", "-C", str(workspace.root), "-c", "user.name=t", "-c", "user.email=t@example.com"]

    def commit():
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-qm", "fixture"], check=True)

    def stop():
        result = subprocess.run(
            [sys.executable, CHECK, "--stop-codex"],
            cwd=workspace.root,
            input="{}",
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout

    assert workspace.run(LOG, "index").returncode == 0
    commit()
    state = workspace.write("docs/changes/reported.json", '["old finding"]')
    assert not stop()
    workspace.write("docs/specs/plan.md", "# Agreed plan\n")
    commit()
    assert "docs/specs/plan.md" in json.loads(stop())["reason"]
    assert not stop()
    saved = json.loads(state.read_text())
    saved["heads"][str(workspace.root.resolve())] = "0" * 40
    state.write_text(json.dumps(saved))
    assert not stop() and "0" * 40 not in state.read_text()


def test_stop_checks_index_only_when_hypothesis_log_is_present(workspace):
    assert workspace.run(LOG, "index").returncode == 0
    index = workspace.write("docs/hypotheses/INDEX.md", "edited by hand\n")
    command = [sys.executable, CHECK, "--stop-codex"]

    def stop():
        return subprocess.run(
            command,
            cwd=workspace.root,
            input="{}",
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    assert "differs from the generated index" in json.loads(stop())["reason"]
    assert workspace.run(LOG, "index").returncode == 0
    assert not stop()
    index.write_text("edited again\n")
    (workspace.root / "skills/hypothesis-log/SKILL.md").unlink()
    assert not stop()


def test_stop_tells_the_human_about_protected_skill_findings(workspace):
    name = "skills/new-skill/scripts/count.py"
    workspace.write(name, "x = 1  # protected violation\n")
    result = subprocess.run(
        [sys.executable, CHECK, "--stop-claude"],
        cwd=workspace.root,
        input="{}",
        capture_output=True,
        text=True,
        check=True,
    )
    reason = json.loads(result.stdout)["reason"]
    assert reason.startswith("Tell the human about these and do not edit them:\n")
    assert "Fix these" not in reason
    assert f"{name!r}: changed, needs approval" in reason
    assert f"{name}:1:" in reason


def test_doctor_checks_team_only_when_chosen_or_installed(workspace):
    doctor = "kit/doctor.py"
    assert workspace.run(doctor).stdout.splitlines() == ["commands.test: passed", "ready"]
    chosen = workspace.run(doctor, "--keep", "run-team")
    assert chosen.returncode == 1
    assert (
        "researcher.kind agy" in chosen.stdout and "researcher.fallback.kind codex" in chosen.stdout
    )
    workspace.write("docs/changes/installed.json", '{"keep": ["run-team"]}')
    assert workspace.run(doctor).stdout == chosen.stdout


def test_doctor_runs_the_target_test_once_and_prints_failure_tail(workspace):
    doctor = "kit/doctor.py"
    workspace.write("target/.keep", "")
    config = workspace.root / "project.toml"
    config.write_text(
        config.read_text()
        .replace('root = "."', 'root = "target"')
        .replace('test = "true"', 'test = "echo run >> count; seq 1 20; exit 9"')
    )
    failed = workspace.run(doctor)
    assert failed.returncode == 1 and "commands.test: failed (exit 9)" in failed.stdout
    assert failed.stdout.splitlines()[-10:] == [str(n) for n in range(11, 21)]
    assert (workspace.root / "target/count").read_text() == "run\n"
    config.write_text(config.read_text().replace("exit 9", "exit 0"))
    passed = workspace.run(doctor, "--run-test")
    assert passed.returncode == 0 and passed.stdout.splitlines() == [
        "commands.test: passed",
        "ready",
    ]


def test_doctor_reports_an_explicit_skip_without_running_command(workspace):
    config = workspace.root / "project.toml"
    config.write_text(config.read_text().replace('test = "true"', 'test = "touch executed"'))
    skipped = workspace.run("kit/doctor.py", "--no-run-test")
    assert skipped.returncode == 0
    assert skipped.stdout.splitlines() == ["commands.test: skipped (--no-run-test)", "ready"]
    assert not (workspace.root / "executed").exists()


def test_research_python_keeps_comments_and_docstrings(workspace):
    source = "\n".join(
        ['"""Document the training entry point."""', "# Explain a data assumption.", "x = 1", ""]
    )
    workspace.write("src/train.py", source)
    workspace.write("kit/builder_helper.py", source)
    result = workspace.run(CHECK)
    lines = result.stdout.splitlines()
    assert result.returncode == 1
    assert len(lines) == 2
    assert all(line.startswith("kit/builder_helper.py:") for line in lines)
