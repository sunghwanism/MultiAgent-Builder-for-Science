import argparse
import json
import re
import sys
from datetime import date
from math import isfinite
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from ledger import COLUMNS, cell, display_status, find, folder, freeze, read, write, write_index

from kit import experiment, project
from kit.experiment import BASELINE

OPEN = ("proposed", "running")


def parse_metric(text: str) -> dict[str, Any]:
    name, direction, minimum = text.split(":")
    if direction not in ("minimize", "maximize") or float(minimum) <= 0:
        raise SystemExit("--primary looks like name:minimize:0.05, with a positive gain")
    return {"name": name, "direction": direction, "minimum_gain": float(minimum)}


def new(args: argparse.Namespace) -> int:
    folder().mkdir(parents=True, exist_ok=True)
    files = sorted(folder().glob("H*-*.md"))
    active = [n["id"] for n in map(read, files) if n["status"] in OPEN]
    if len(active) >= project.intent("budget.parallel_experiments"):
        raise SystemExit(f"conclude one first: {', '.join(active)}")
    metric = parse_metric(args.primary) if args.primary else project.intent("primary_metric")
    number = max((int(file.name.split("-")[0][1:]) for file in files), default=0) + 1
    note = {
        "id": f"H{number:03}",
        "title": args.title,
        "status": "proposed",
        "created": date.today().isoformat(),
        "claim": args.claim,
        "change": args.change,
        "held_fixed": args.held_fixed,
        "refuted_if": args.refuted_if,
        "primary": {**metric, "baseline": args.baseline},
        BASELINE: experiment.baseline(args),
        "guardrails": project.intent("guardrails"),
        "result": "",
        "lesson": "",
        "frozen": "",
        "runs": [],
        "notes": "",
    }
    if args.exploration:
        note["exploration"] = experiment.selected_try(args)
    slug = re.sub(r"[^\w]+", "-", args.title.lower()).strip("-")
    path = folder() / f"{note['id']}-{slug}.md"
    write(path, note)
    print(path.relative_to(project.target()))
    return 0


def gain(primary: dict[str, Any], value: float, baseline: float) -> float:
    difference = value - baseline
    return difference if primary["direction"] == "maximize" else -difference


def broken_guardrails(note: dict[str, Any], metrics: dict[str, float]) -> list[str]:
    return [
        g["name"]
        for g in note["guardrails"]
        if not (
            metrics[g["name"]] <= g["limit"]
            if g["kind"] == "max"
            else metrics[g["name"]] >= g["limit"]
        )
    ]


def check_seed(note: dict[str, Any], seed: int) -> None:
    seeds = note.get("exploration", {}).get("seeds", [])
    if seed in seeds:
        raise SystemExit("use a seed that was not used in exploration")
    if any(
        r["stage"] == "confirm" and r["seed"] == str(seed) and r["gain"] != "-"
        for r in note["runs"]
    ):
        raise SystemExit("this seed already has a completed confirmation run")


def artifact_directory(value: str) -> Path:
    target = project.target()
    runs = project.path("runs").resolve()
    directory = (target / value).resolve()
    if runs == target or not runs.is_relative_to(target) or not directory.is_relative_to(runs):
        raise SystemExit("--artifacts must be under paths.runs inside the target project")
    relative = directory.relative_to(target).as_posix()
    if not directory.is_dir() or cell(relative).strip() != relative or "\r" in relative:
        raise SystemExit("--artifacts must be an existing directory with a loggable path")
    return directory


def artifact_file(value: str, directory: Path, option: str) -> Path:
    path = (project.target() / value).resolve()
    if not path.is_relative_to(directory) or not path.is_file():
        raise SystemExit(f"{option} must be a file inside --artifacts")
    relative = path.relative_to(project.target()).as_posix()
    if cell(relative).strip() != relative or "\r" in relative:
        raise SystemExit(f"{option} must have a loggable path")
    return path


def run(args: argparse.Namespace) -> int:
    path = find(args.id)
    note = read(path)
    if note["status"] not in OPEN:
        raise SystemExit(f"{args.id} is {note['status']}; open a new hypothesis")
    if args.stage == "confirm":
        check_seed(note, args.seed)
    if args.outcome == "ok" and not args.metrics:
        raise SystemExit("a completed run needs --metrics")
    if args.metrics and args.outcome != "ok":
        raise SystemExit("use --evidence for a failed or killed run")
    artifacts = artifact_directory(args.artifacts)
    candidate = artifact_file(args.metrics, artifacts, "--metrics") if args.metrics else None
    baseline = note["primary"]["baseline"]
    if args.stage == "confirm" and args.metrics:
        if not args.baseline_metrics:
            raise SystemExit("a completed confirmation needs --baseline-metrics")
        baseline_path = artifact_file(args.baseline_metrics, artifacts, "--baseline-metrics")
        metrics = read_metrics(baseline_path, [note["primary"]["name"]])
        baseline = metrics[note["primary"]["name"]]
    elif args.baseline_metrics:
        raise SystemExit("--baseline-metrics is only for completed confirmation runs")
    score = measure(note, candidate, baseline) if candidate else ("-", "-", args.outcome)
    evidence = candidate
    if evidence is None and args.evidence:
        evidence = artifact_file(args.evidence, artifacts, "--evidence")
    entry = [
        len(note["runs"]) + 1,
        date.today().isoformat(),
        args.stage,
        args.seed,
        cell(args.did),
        *score,
        evidence.relative_to(project.target()) if evidence else "-",
        baseline if candidate else "-",
        artifacts.relative_to(project.target()),
    ]
    if not note["runs"]:
        note["frozen"] = freeze(note)
    note["runs"].append(dict(zip(COLUMNS, map(str, entry), strict=True)))
    note["status"] = "running"
    write(path, note)
    print(f"{args.id} run {entry[0]}: {score[0]} gain {score[1]} guardrails {score[2]}")
    return 0


def read_metrics(file: Path, needed: list[str]) -> dict[str, float]:
    metrics = json.loads(file.read_text())["metrics"]
    missing = [
        name
        for name in needed
        if type(metrics.get(name)) not in (int, float) or not isfinite(metrics[name])
    ]
    if missing:
        raise SystemExit(f"{file} lacks finite metrics: {', '.join(missing)}")
    return metrics


def measure(note: dict[str, Any], file: Path, baseline: float) -> tuple[float, float, str]:
    needed = [note["primary"]["name"], *(g["name"] for g in note["guardrails"])]
    metrics = read_metrics(file, needed)
    value = metrics[note["primary"]["name"]]
    broken = broken_guardrails(note, metrics)
    return (
        value,
        round(gain(note["primary"], value, baseline), 6),
        ("broke " + ", ".join(broken) if broken else "ok"),
    )


def conclude(args: argparse.Namespace) -> int:
    path = find(args.id)
    note = read(path)
    if note["status"] != "running":
        raise SystemExit(f"{args.id} is {note['status']}; only a running hypothesis can conclude")
    passed, evidence = experiment.confirmed(note)
    if (args.verdict == "supported") != passed:
        raise SystemExit(f"{args.verdict} contradicts the record: {evidence}")
    note.update(status=args.verdict, result=f"{args.result} ({evidence})", lesson=args.lesson)
    if args.reviewed_by is not None:
        note["reviewed_by"] = reviewer(args.reviewed_by)
    write(path, note)
    print(f"{args.id} {display_status(note)}: {evidence}")
    return 0


def reviewer(name: str) -> str:
    if not name.strip():
        raise SystemExit("reviewer name must not be empty")
    return name.strip()


def review(args: argparse.Namespace) -> int:
    path = find(args.id)
    note = read(path)
    if note["status"] in OPEN:
        raise SystemExit("record the review after the verdict")
    if not args.text.strip():
        raise SystemExit("--text must not be empty")
    note["reviewed_by"] = reviewer(args.by)
    note["review_finding"] = args.text.strip()
    write(path, note)
    return 0


def show(_: argparse.Namespace) -> int:
    for file in sorted(folder().glob("H*-*.md")):
        note = read(file)
        print(f"{note['id']} [{display_status(note)}] {note['claim']} -> {note['lesson'] or '...'}")
    return 0


def annotate(args: argparse.Namespace) -> int:
    path = find(args.id)
    note = read(path)
    if args.text.strip() == "":
        raise SystemExit("--text must not be empty")
    if args.command == "test":
        if note["status"] in OPEN:
            raise SystemExit("record test results after the verdict")
        note.setdefault("test_results", []).append(cell(args.text))
    else:
        note["notes"] = "\n\n".join(text for text in (note["notes"], args.text.strip()) if text)
    write(path, note)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    menu = parser.add_subparsers(dest="command", required=True)
    for name, action, flags in [
        ("new", new, ["title", "claim", "change", "held-fixed", "refuted-if"]),
        ("explore", experiment.explore, ["batch", "config", "split"]),
        ("run", run, ["did"]),
        ("conclude", conclude, ["result", "lesson"]),
        ("review", review, ["by", "text"]),
        ("note", annotate, ["text"]),
        ("test", annotate, ["text"]),
        ("list", show, []),
        ("index", write_index, []),
    ]:
        command = menu.add_parser(name)
        command.set_defaults(action=action)
        if name in ("run", "conclude", "review", "note", "test"):
            command.add_argument("id")
        for flag in flags:
            command.add_argument(f"--{flag}", required=True)
        if name == "new":
            command.add_argument("--baseline", type=float, required=True)
            command.add_argument("--baseline-command", required=True)
            command.add_argument("--baseline-seconds", type=float, required=True)
            command.add_argument("--baseline-ends-by-itself", action="store_true")
            command.add_argument("--exploration", help="batch:try selected before confirmation")
            command.add_argument("--confirm-split")
            command.add_argument("--same-split", help="reason for reusing an exploration split")
            command.add_argument(
                "--untried",
                help="reason for exceeding the exploration ceiling or skipping kinds or re-scores",
            )
            command.add_argument("--primary", help="name:direction:minimum_gain, else from intent")
        if name == "explore":
            command.add_argument("--kind", choices=experiment.KINDS, action="append", required=True)
            command.add_argument("--seconds", type=float, required=True)
            command.add_argument("--metric", type=float)
        if name in ("run", "explore"):
            command.add_argument("--seed", type=int, required=True)
            command.add_argument("--outcome", choices=["ok", "failed", "killed"], default="ok")
        if name == "run":
            command.add_argument("--stage", choices=["smoke", "search", "confirm"], required=True)
            command.add_argument(
                "--artifacts", required=True, help="run directory under paths.runs"
            )
            command.add_argument("--metrics")
            command.add_argument("--baseline-metrics")
            command.add_argument("--evidence")
        if name == "conclude":
            command.add_argument("--reviewed-by")
            verdicts = ["supported", "refuted", "inconclusive"]
            command.add_argument("--verdict", choices=verdicts, required=True)
    args = parser.parse_args()
    if args.command == "index":
        write_index()
        return 0
    return args.action(args)


if __name__ == "__main__":
    raise SystemExit(main())
