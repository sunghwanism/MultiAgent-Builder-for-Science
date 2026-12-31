import argparse
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kit import merge, project

FIELD = re.compile(r"^(\w+) = .*<FILL: ([^>]*)>")
MODELS = {
    "claude": ({"model": "sonnet", "effort": "medium"}, {"model": "haiku", "effort": "low"}),
    "codex": (
        {"model": "gpt-6.2-sol", "effort": "medium"},
        {"model": "gpt-6-luna", "effort": "low"},
    ),
    "agy": ({"model": "pro"}, {"model": "flash"}),
}


def unfilled(file: str) -> list[str]:
    section = ""
    found: list[str] = []
    for line in (project.root() / file).read_text().splitlines():
        if line.startswith("["):
            section = line.strip("[]") + "."
        elif match := FIELD.match(line):
            found.append(f"{file}: {section}{match[1]} - {match[2]}")
    return found


def team_draft(clis: list[str]) -> str:
    team = tomllib.loads((project.root() / "team.toml").read_text())
    if team["lead"] not in clis:
        team["lead"] = clis[0]
    for member in team["agents"].values():
        if member["kind"] not in clis:
            member.pop("effort", None)
            member.update(kind=clis[0], **MODELS[clis[0]][0])
        fallback = member.get("fallback")
        if fallback and (
            fallback["kind"] not in clis
            or (
                fallback["kind"] == member["kind"]
                and (len(clis) > 1 or fallback["model"] == member["model"])
            )
        ):
            other = next((cli for cli in clis if cli != member["kind"]), member["kind"])
            member["fallback"] = {"kind": other, **MODELS[other][1]}
    tables = [
        (f"[{'.'.join(map(merge.toml_key, path))}]\n" if path else "") + merge.toml_values(values)
        for path, values in merge.toml_tables(team)
    ]
    return "\n".join(tables)


def team_problems(chosen: list[str]) -> list[str]:
    state = project.installed()
    installed = json.loads(state.read_text()).get("keep", []) if state.is_file() else []
    if "run-team" not in chosen and "run-team" not in installed:
        return []
    clis = project.setting("target.clis")
    team = tomllib.loads((project.root() / "team.toml").read_text())
    problems = []
    for role, member in team["agents"].items():
        for label, record in ((role, member), (f"{role}.fallback", member.get("fallback"))):
            if record and record["kind"] not in clis:
                problems.append(f"team.toml: {label}.kind {record['kind']} is not in target.clis")
    return problems


def run_test() -> bool:
    try:
        command = project.setting("commands.test")
        done = subprocess.run(
            command,
            shell=True,
            cwd=project.target(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
    except (OSError, SystemExit) as error:
        print(f"commands.test: failed ({error})")
        return False
    if done.returncode == 0:
        print("commands.test: passed")
        return True
    print(f"commands.test: failed (exit {done.returncode})")
    for line in done.stdout.strip().splitlines()[-10:]:
        print(line)
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--team", nargs="+", choices=MODELS)
    parser.add_argument("--keep", nargs="+", default=[], help="parts chosen for installation")
    testing = parser.add_mutually_exclusive_group()
    testing.add_argument("--run-test", action="store_true", default=True)
    testing.add_argument("--no-run-test", action="store_false", dest="run_test")
    args = parser.parse_args()
    if args.team:
        print(team_draft(args.team), end="")
        return 0
    missing = unfilled("intent/intent.toml") + unfilled("project.toml")
    missing += team_problems(args.keep)
    test_ok = True
    if not args.run_test:
        print("commands.test: skipped (--no-run-test)")
    elif any(item.startswith("project.toml: commands.test ") for item in missing):
        print("commands.test: skipped (command is unconfigured)")
    else:
        test_ok = run_test()
    if missing:
        print("\n".join(missing))
    elif test_ok:
        print("ready")
    return 0 if not missing and test_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
