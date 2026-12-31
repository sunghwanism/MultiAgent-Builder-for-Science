import json
import subprocess

HERE = "skills/evaluate-agents/scripts"


def test_dead_path_and_idle_rule_are_reported(workspace):
    assert "does not exist" not in workspace.run(f"{HERE}/inspect_parts.py").stdout
    workspace.write("skills/x/SKILL.md", "Run `skills/x/scripts/gone.py` and `lost.py`.\n")
    active = '{"sources": ["rules/idle.md", "rules/code.md"]}'
    workspace.write("docs/changes/installed.json", active)
    workspace.write("rules/idle.md", '---\npaths:\n  - "**/*.zig"\n---\n# Idle\n')
    done = workspace.run(f"{HERE}/inspect_parts.py")
    assert done.returncode == 1
    assert "skills/x/scripts/gone.py does not exist" in done.stdout
    assert "lost.py is no script here" in done.stdout
    assert "rules/idle.md: matches no file" in done.stdout
    assert "rules/code.md" not in done.stdout


def test_change_is_recorded_once_and_closed_once(workspace):
    script = f"{HERE}/changes.py"
    workspace.write("a.txt", "a")
    for args in (
        ["add", "-A"],
        ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "a"],
    ):
        subprocess.run(["git", *args], cwd=workspace.root, check=True)
    given = ["open", "short", "--part", "add-part", "--why", "s#1", "--expect", "fewer questions"]
    assert workspace.run(script, *given).returncode == 0
    assert "already in the ledger" in workspace.run(script, *given).stderr
    assert "wait, 0/" in workspace.run(script, "due", HOME=str(workspace.root)).stdout
    ending = ["close", "short", "--verdict", "kept", "--result", "seen"]
    assert workspace.run(script, *ending).returncode == 0
    assert "no open change" in workspace.run(script, *ending).stderr
    lines = (workspace.root / "docs/changes/ledger.jsonl").read_text().splitlines()
    assert [json.loads(line)["name"] for line in lines] == ["short", "short"]


def test_trigger_run_counts_both_kinds_of_mistake(workspace):
    fake = workspace.write(
        "fake_bin/claude",
        "#!/bin/sh\n"
        'case "$2" in *slurm*) s=slurm-ops;; *) s=other;; esac\n'
        'echo \'{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Skill",'
        '"input":{"skill":"\'$s\'"}}]}}\'\n',
    )
    fake.chmod(0o755)
    cases = 'should = ["use slurm", "queue it"]\nshould_not = ["slurm history", "hello"]\n'
    workspace.write("skills/slurm-ops/evals.toml", cases)
    done = workspace.run(f"{HERE}/triggers.py", "slurm-ops", "--cli", "claude")
    assert "MISSED: queue it" in done.stdout and "FALSE ALARM: slurm history" in done.stdout
    assert "2/4 right" in done.stdout
