import argparse
import json
import re
import sys
from math import isfinite
from pathlib import Path
from statistics import mean
from typing import Any

from kit import project

BASELINE = "baseline_run"
FULL_SHARE = 0.9
KINDS = ("speed", "optimizer", "schedule", "regularization", "data", "architecture", "other")


def full_budget(record: dict[str, Any]) -> bool:
    budget = record.get("budget_seconds")
    command = record.get("command")
    seconds = record.get("seconds")
    return (
        isinstance(command, str)
        and bool(command.strip())
        and type(budget) in (int, float)
        and isfinite(budget)
        and budget >= 0
        and budget == project.intent("budget.run_seconds", 0)
        and type(seconds) in (int, float)
        and isfinite(seconds)
        and seconds >= 0
        and (
            record.get("ends_by_itself") is True or (budget > 0 and seconds >= FULL_SHARE * budget)
        )
    )


def baseline(args: argparse.Namespace) -> dict[str, Any]:
    budget = project.intent("budget.run_seconds", 0)
    if type(budget) not in (int, float) or not isfinite(budget) or budget < 0:
        raise SystemExit("budget.run_seconds must be a nonnegative number")
    if not isfinite(args.baseline_seconds) or args.baseline_seconds < 0:
        raise SystemExit("--baseline-seconds must be finite and nonnegative")
    if args.baseline_seconds < FULL_SHARE * budget and not args.baseline_ends_by_itself:
        raise SystemExit(
            f"the baseline used {args.baseline_seconds:g} of {budget:g} seconds; give it the whole "
            "budget, or pass --baseline-ends-by-itself if the human's command stops earlier"
        )
    if not args.baseline_command.strip() or not isfinite(args.baseline):
        raise SystemExit("record the baseline command and a finite metric")
    record = {
        "command": args.baseline_command,
        "seconds": args.baseline_seconds,
        "budget_seconds": budget,
        "ends_by_itself": budget == 0 or args.baseline_ends_by_itself,
    }
    if budget > 0:
        record["budget_share"] = round(args.baseline_seconds / budget, 3)
    return record


def exploration_file(batch: str) -> Path:
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", batch):
        raise SystemExit("use a name with letters, digits, dashes or underscores for --batch")
    return project.path("hypotheses") / f"explore-{batch}.jsonl"


def tries(file: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in file.read_text().splitlines()] if file.exists() else []


def untried_kinds(records: list[dict[str, Any]]) -> list[str]:
    tried = {kind for item in records for kind in item.get("kinds", [])}
    required = set(KINDS) - {"schedule", "other"}
    if project.intent("budget.run_seconds", 0) <= 0:
        required.remove("speed")
    return [kind for kind in KINDS if kind in required and kind not in tried]


def search_size(records: list[dict[str, Any]]) -> dict[str, int]:
    return {"configs": len({item["config"] for item in records}), "tries": len(records)}


def ceiling_exceeded(configs: int) -> str:
    ceiling = project.intent("exploration.tries", 40)
    if ceiling and configs > ceiling:
        return (
            f"Exploration config ceiling exceeded: {configs} configs recorded, ceiling {ceiling}."
        )
    return ""


def best_of(search: dict[str, Any]) -> str:
    if "configs" in search:
        return f"best of {search['configs']} configs, {search['tries']} runs"
    return f"best of {search['tries']} tries"


def explore(args: argparse.Namespace) -> int:
    file = exploration_file(args.batch)
    if not isfinite(args.seconds) or args.seconds < 0:
        raise SystemExit("--seconds must be finite and nonnegative")
    if args.metric is not None and not isfinite(args.metric):
        raise SystemExit("--metric must be finite")
    if args.outcome == "ok" and args.metric is None:
        raise SystemExit("a completed try needs --metric")
    if not args.split.strip():
        raise SystemExit("--split must not be empty")
    item = {
        "split": args.split.strip(),
        "config": args.config,
        "kinds": list(dict.fromkeys(args.kind)),
        "seconds": args.seconds,
        "seed": args.seed,
        "outcome": args.outcome,
        "metric": args.metric,
    }
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("a") as output:
        output.write(json.dumps(item) + "\n")
    records = tries(file)
    size = search_size(records)
    seconds = sum(item["seconds"] for item in records)
    print(
        f"{file.name}: {size['configs']} configs, {size['tries']} runs, {seconds:g} seconds total"
    )
    print("Required kinds not tried yet: " + (", ".join(untried_kinds(records)) or "none"))
    if any("kinds" not in item for item in records):
        print("Kinds were not recorded for older tries.")
    if message := ceiling_exceeded(size["configs"]):
        print(f"{message} Stop exploring.", file=sys.stderr)
        return 1
    return 0


def selected_try(args: argparse.Namespace) -> dict[str, Any]:
    batch, _, number = args.exploration.partition(":")
    reason = args.untried
    records = tries(exploration_file(batch))
    if not number.isdecimal() or not 1 <= int(number) <= len(records):
        raise SystemExit("--exploration must refer to a recorded batch:try")
    chosen = records[int(number) - 1]
    if chosen["outcome"] != "ok":
        raise SystemExit("choose a completed exploration try")
    selection = {
        "batch": batch,
        **search_size(records),
        "selected": int(number),
        "config": chosen["config"],
        "seeds": sorted({item["seed"] for item in records}),
        **confirmation_split(args, records),
    }
    if message := ceiling_exceeded(selection["configs"]):
        if not reason or not reason.strip():
            raise SystemExit(f"{message} Give a reason with --untried.")
        selection["ceiling_reason"] = reason.strip()
    if any("kinds" not in item for item in records):
        print("Kinds were not recorded for older tries. Search coverage is unknown.")
        selection["kinds_unknown"] = True
    elif missing := untried_kinds(records):
        if not reason or not reason.strip():
            raise SystemExit(f"Untried kinds: {', '.join(missing)}. Give a reason with --untried.")
        selection["untried"] = missing
        selection["untried_reason"] = reason.strip()
    scores = {
        (item["seed"], item.get("split"))
        for item in records
        if item["config"] == chosen["config"] and item["outcome"] == "ok"
    }
    if len(scores) < 3:
        if not reason or not reason.strip():
            raise SystemExit(
                "Re-score the selected config on different seeds or splits until it has three "
                "completed tries, or give a reason with --untried."
            )
        selection["rescore_reason"] = reason.strip()
    return selection


def confirmation_split(args: argparse.Namespace, records: list[dict[str, Any]]) -> dict[str, Any]:
    split = (args.confirm_split or "").strip()
    if not split:
        raise SystemExit("--exploration requires --confirm-split")
    reason = (args.same_split or "").strip()
    reused = any(item.get("split") == split and item.get("metric") is not None for item in records)
    if reused and not reason:
        raise SystemExit(f"Exploration scored on {split}. Give a reason with --same-split.")
    selection: dict[str, Any] = {"confirm_split": split}
    if reason:
        selection["same_split_reason"] = reason
    if any(not item.get("split") for item in records):
        print("Splits were not recorded for older tries. Sample overlap is unknown.")
        selection["splits_unknown"] = True
    return selection


def confirmed(note: dict[str, Any]) -> tuple[bool, str]:
    runs = [r for r in note["runs"] if r["stage"] == "confirm" and r["gain"] != "-"]
    seeds = sorted({int(r["seed"]) for r in runs})
    needed = project.intent("confirmation.seeds")
    broken = [r["#"] for r in runs if r["guardrails"] != "ok"]
    evidence = [f"{len(seeds)} of {needed} confirmation seeds: {seeds}"]
    average = mean(float(r["gain"]) for r in runs) if runs else None
    if runs:
        legacy = any(r["baseline"] == "-" for r in runs)
        baselines = [
            float(r["baseline"]) if r["baseline"] != "-" else note["primary"]["baseline"]
            for r in runs
        ]
        candidate = mean(float(r["primary"]) for r in runs)
        evidence += [f"baseline mean {mean(baselines):.6g}", f"candidate mean {candidate:.6g}"]
        if legacy:
            evidence.append(f"mean gain {average:.6g} (includes legacy single-baseline runs)")
        paired = [float(r["gain"]) for r in runs if r["baseline"] != "-"]
        if paired:
            evidence.append(f"mean paired gain {mean(paired):.6g}")
        else:
            evidence.append("mean paired gain unavailable")
    else:
        evidence.append("baseline mean, candidate mean and mean paired gain unavailable")
    evidence.append(f"guardrails broken in {broken}")
    if search := note.get("exploration"):
        evidence.append(best_of(search))
    passed = (
        len(seeds) >= needed
        and average is not None
        and average >= note["primary"]["minimum_gain"]
        and not broken
    )
    return passed, ", ".join(evidence)
