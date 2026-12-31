import hashlib
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from kit import project, report


def file() -> Path:
    return project.path("runs") / "slurm" / "ledger.jsonl"


def append(entry: dict[str, Any]) -> None:
    file().parent.mkdir(parents=True, exist_ok=True)
    with file().open("a") as handle:
        handle.write(json.dumps(entry) + "\n")


def jobs() -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for line in file().read_text().splitlines() if file().exists() else []:
        entry = json.loads(line)
        found.setdefault(entry["job_id"], {}).update(entry)
    return found


def fingerprint(job: dict[str, Any]) -> str:
    content = json.dumps(job, sort_keys=True) + report.revision()
    return hashlib.sha256(content.encode()).hexdigest()[:12]
