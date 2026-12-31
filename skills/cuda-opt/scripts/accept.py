import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from kit import project, report


def load(label: str) -> dict[str, Any]:
    file = project.path("runs") / "bench" / f"{label}.json"
    if not file.is_file():
        raise SystemExit(f"no benchmark named {label}; run bench.py first")
    return json.loads(file.read_text())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hypothesis", required=True)
    parser.add_argument("--before", required=True)
    parser.add_argument("--after", required=True)
    parser.add_argument("--change", required=True, help="the one thing that differs")
    args = parser.parse_args()
    before, after = load(args.before), load(args.after)
    if args.before == args.after or before["settings"] != after["settings"]:
        raise SystemExit("compare two labels measured with identical settings")

    equivalence = report.location(args.hypothesis, "equivalence")
    same_numbers = (
        equivalence.is_file()
        and (record := json.loads(equivalence.read_text()))["passed"]
        and record["revision"] == report.revision()
    )
    limits = project.intent("optimization")
    speedup = before["wall_ms"]["median"] / after["wall_ms"]["median"]
    memory = (
        after["peak_memory_gb"] / before["peak_memory_gb"] if before["peak_memory_gb"] else None
    )
    checks = {
        "equivalent": same_numbers,
        "finite": before["finite"] and after["finite"],
        "faster": speedup >= limits["minimum_speedup"],
        "memory": memory is None or memory <= limits["maximum_memory_ratio"],
    }
    body = {
        "change": args.change,
        "speedup": speedup,
        "memory_ratio": memory,
        "checks": checks,
        "before": before,
        "after": after,
    }
    return report.save(args.hypothesis, "speedup", all(checks.values()), body)


if __name__ == "__main__":
    raise SystemExit(main())
