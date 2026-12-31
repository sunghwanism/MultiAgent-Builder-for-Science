import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ledger

ACTIVE = {"PENDING", "RUNNING", "CONFIGURING", "COMPLETING", "SUSPENDED", "REQUEUED"}
SCHEDULER = {
    "COMPLETED": "COMPLETED",
    "OUT_OF_MEMORY": "OOM",
    "TIMEOUT": "TIMEOUT",
    "DEADLINE": "TIMEOUT",
    "NODE_FAIL": "NODE_FAIL",
    "BOOT_FAIL": "NODE_FAIL",
    "PREEMPTED": "PREEMPTED",
    "CANCELLED": "CANCELLED",
}
LOG_PATTERNS = [
    ("OOM", r"out of memory|OutOfMemoryError|oom[-_ ]kill"),
    ("DIST_HANG", r"[Ww]atchdog caught collective|collective operation timeout|Timeout at NCCL"),
    ("DIST_HANG", r"Timed out initializing process group|DistStoreError"),
    ("CODE_ERROR", r"Traceback \(most recent call last\)|command not found|[Ss]egmentation fault"),
]


def tail(log: str) -> str:
    file = Path(log)
    return file.read_text(errors="replace")[-20000:] if file.is_file() else ""


def classify(states: list[str], log: str) -> str:
    if states and states[0] in ACTIVE:
        return "ACTIVE"
    if states and states[0] == "COMPLETED":
        return "COMPLETED"
    if "OUT_OF_MEMORY" in states:
        return "OOM"
    for name, pattern in LOG_PATTERNS:
        if re.search(pattern, log):
            return name
    return SCHEDULER.get(states[0], "UNKNOWN") if states else "UNKNOWN"


def accounting(ids: list[str]) -> dict[str, list[str]]:
    query = ["sacct", "-j", ",".join(ids), "--parsable2", "--noheader", "--format=JobID,State"]
    listing = subprocess.run(query, capture_output=True, text=True, check=True).stdout
    states: dict[str, list[str]] = {}
    for line in listing.splitlines():
        job, state = line.split("|")
        states.setdefault(job.split(".")[0], []).append(state.split()[0])
    return states


def main() -> int:
    jobs = ledger.jobs()
    waiting = [key for key, job in jobs.items() if job.get("state", "ACTIVE") == "ACTIVE"]
    states = accounting(waiting) if waiting else {}
    for key in waiting:
        log = tail(jobs[key]["log"])
        state = classify(states[key], log) if key in states else "ACTIVE"
        if state != "ACTIVE":
            ledger.append({"job_id": key, "state": state})
        last = [line for line in log.splitlines() if line.strip()][-3:]
        print(json.dumps({"job": key, "name": jobs[key]["name"], "state": state, "log": last}))
    if not waiting:
        print("no job is waiting for a result")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
