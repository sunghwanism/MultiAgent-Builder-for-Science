import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from kit import experiment, project, report


def problem_with(hypothesis: str, kind: str, revision: str) -> str | None:
    file = report.location(hypothesis, kind)
    if not file.is_file():
        return "no report"
    data = report.verified(file)
    if data is None:
        return "report digest missing or mismatched. Rerun its script."
    record = json.loads(data)
    if record["revision"] != revision:
        return f"made for {record['revision']}, code is now {revision}"
    return None if record["passed"] else "failed"


def verdict(hypothesis: str) -> str | None:
    files = list(project.path("hypotheses").glob(f"{hypothesis}-*.md"))
    if len(files) != 1:
        return "no hypothesis file"
    lines = files[0].read_text().split("---\n", 2)
    if len(lines) != 3 or 'status: "supported"' not in lines[1].splitlines():
        return "not supported yet"
    fields = dict(line.split(": ", 1) for line in lines[1].splitlines() if ": " in line)
    try:
        baseline = json.loads(fields.get(experiment.BASELINE, "{}"))
    except json.JSONDecodeError:
        return "invalid baseline record"
    if not isinstance(baseline, dict) or not experiment.full_budget(baseline):
        return "headline requires a recorded full-budget baseline"
    try:
        reviewer = json.loads(fields.get("reviewed_by", "null"))
    except json.JSONDecodeError:
        return "invalid reviewer record"
    if not isinstance(reviewer, str) or not reviewer.strip():
        return "supported, not reviewed"
    return None


def exit_problem(command: list[str] | str) -> str | None:
    shell = isinstance(command, str)
    done = subprocess.run(
        command, shell=shell, cwd=project.target(), capture_output=True, text=True
    )
    return None if done.returncode == 0 else (done.stdout + done.stderr).strip()[-600:]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("hypothesis")
    parser.add_argument("--kind", choices=["model", "optimization"], required=True)
    args = parser.parse_args()
    revision = report.revision()
    results = {
        kind: problem_with(args.hypothesis, kind, revision)
        for kind in project.setting(f"gate.{args.kind}")
    }
    results["hypothesis"] = verdict(args.hypothesis)
    results["rules"] = exit_problem([sys.executable, str(project.root() / "rules/check.py")])
    results["unit_tests"] = exit_problem(project.setting("commands.test"))
    for name, problem in results.items():
        print(f"pass {name}" if problem is None else f"FAIL {name}: {problem}")
    return 1 if any(results.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
