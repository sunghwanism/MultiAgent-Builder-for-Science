import argparse
import csv
import hashlib
import json
import sys
from collections.abc import Iterator
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from kit import project, report


def fingerprint(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()[:16]


def samples(source: Path, key: str | None) -> Iterator[str]:
    if source.is_dir():
        for file in sorted(p for p in source.rglob("*") if p.is_file()):
            yield fingerprint(file.read_bytes())
    elif source.suffix == ".csv":
        with source.open(newline="") as handle:
            for row in csv.DictReader(handle):
                yield row[key] if key else fingerprint(json.dumps(row, sort_keys=True).encode())
    elif source.suffix == ".jsonl":
        for line in source.read_text().splitlines():
            row = json.loads(line)
            yield str(row[key]) if key else fingerprint(json.dumps(row, sort_keys=True).encode())
    elif source.suffix in (".txt", ".lst"):
        yield from (line.strip() for line in source.read_text().splitlines() if line.strip())
    else:
        raise SystemExit(f"{source}: use a folder, .csv, .jsonl, .txt or .lst of sample ids")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hypothesis", required=True)
    parser.add_argument("--key", help="csv or jsonl field that identifies a sample or its group")
    args = parser.parse_args()
    splits = {
        name: set(samples(project.target() / source, args.key))
        for name, source in project.setting("splits").items()
    }
    empty = [name for name, items in splits.items() if not items]
    if empty:
        raise SystemExit(f"empty splits: {', '.join(empty)}")
    overlap = {f"{a}/{b}": len(splits[a] & splits[b]) for a, b in combinations(splits, 2)}
    sizes = {name: len(items) for name, items in splits.items()}
    body = {"key": args.key or "content", "sizes": sizes, "overlap": overlap}
    return report.save(args.hypothesis, "split_overlap", not any(overlap.values()), body)


if __name__ == "__main__":
    raise SystemExit(main())
