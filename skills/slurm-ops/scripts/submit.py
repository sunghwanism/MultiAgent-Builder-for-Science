import argparse
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ledger

from kit import project

NEEDED = ["name", "command", "smoke_command", "nodes", "gpus_per_node", "cpus_per_task"]
NEEDED += ["memory", "time", "output_dir", "required_environment"]
FIX_FIRST = {"OOM", "CODE_ERROR", "DIST_HANG", "UNKNOWN"}
SMOKE_TIME = "00:15:00"
BODY = """set -euo pipefail
{environment}
finished="{output}/{name}.finished"
if [ -e "$finished" ]; then
  exit 0
fi
signaled=0
{command} &
child=$!
forward() {{
  signaled=1
  kill -USR1 "$child"
}}
trap forward USR1
status=0
wait "$child" || status=$?
while kill -0 "$child" 2>/dev/null; do
  status=0
  wait "$child" || status=$?
done
if [ "$status" -eq 0 ] && [ "$signaled" -eq 0 ] && [ -n "{mark}" ]; then
  touch "$finished"
fi
exit "$status"
"""


def hours(limit: str) -> float:
    match = re.fullmatch(r"(?:(\d+)-)?(\d+):(\d{2}):(\d{2})", limit)
    if not match:
        raise SystemExit(f"time must look like HH:MM:SS or D-HH:MM:SS, got {limit!r}")
    days, hour, minute, second = (int(part or 0) for part in match.groups())
    return days * 24 + hour + minute / 60 + second / 3600


def problems(job: dict[str, Any], smoke: bool) -> list[str]:
    missing = [key for key in NEEDED if key not in job]
    if missing:
        return [f"missing {key}" for key in missing]
    found = [
        f"${name} is not set" for name in job["required_environment"] if name not in os.environ
    ]
    if not re.fullmatch(r"[\w.-]+", job["name"]):
        found.append("name may use letters, digits, dot, dash and underscore")
    output = project.target() / job["output_dir"]
    output.mkdir(parents=True, exist_ok=True)
    free_gb, floor = shutil.disk_usage(output).free / 1e9, project.setting("slurm.min_free_gb")
    if free_gb < floor:
        found.append(f"{free_gb:.0f} GB free in {output}, needs {floor}")
    long = hours(job["time"]) > project.setting("slurm.long_job_hours")
    resume = job.get("resume", {})
    wanted = ["checkpoint_dir", "signal_seconds", "resume_test"]
    if long and not smoke:
        found += [f"long job without resume.{key}" for key in wanted if not resume.get(key)]
        if resume.get("resume_test") and not (project.target() / resume["resume_test"]).is_file():
            found.append(f"{resume['resume_test']} does not exist")
    if smoke:
        return found
    history = [j for j in ledger.jobs().values() if j["fingerprint"] == ledger.fingerprint(job)]
    if not any(j["smoke"] and j.get("state") == "COMPLETED" for j in history):
        found.append("no completed smoke job for this exact code and config")
    failed = [j for j in history if not j["smoke"] and j.get("state") in FIX_FIRST]
    if failed:
        found.append(f"job {failed[-1]['job_id']} ended in {failed[-1]['state']}; change something")
    return found


def render(job: dict[str, Any], smoke: bool) -> str:
    output = project.target() / job["output_dir"]
    options = {
        "job-name": job["name"] + ("-smoke" if smoke else ""),
        "partition": project.setting("slurm.partition"),
        "account": project.setting("slurm.account"),
        "nodes": job["nodes"],
        "gpus-per-node": job["gpus_per_node"],
        "cpus-per-task": job["cpus_per_task"],
        "mem": job["memory"],
        "time": SMOKE_TIME if smoke else job["time"],
        "output": f"{output}/%x-%j.out",
        "chdir": project.target(),
    }
    if "resume" in job:
        options["signal"] = f"B:USR1@{job['resume']['signal_seconds']}"
    header = "\n".join(f"#SBATCH --{key}={value}" for key, value in options.items())
    body = BODY.format(
        environment="\n".join(f': "${{{name}:?}}"' for name in job["required_environment"]),
        output=output,
        name=job["name"],
        command=job["smoke_command"] if smoke else job["command"],
        mark="" if smoke else "yes",
    )
    return f"#!/bin/bash\n{header}\n{body}"


def sbatch(script: str, *options: str) -> str:
    done = subprocess.run(["sbatch", *options], input=script, capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"sbatch refused: {done.stderr.strip()}")
    return done.stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="Dry run unless --submit is given.")
    parser.add_argument("job", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--chain", type=int, default=1, help="jobs that resume one another")
    args = parser.parse_args()
    job = tomllib.loads(args.job.read_text())
    found = problems(job, args.smoke)
    if args.chain > 1 and (args.smoke or "resume" not in job):
        found.append("a chain needs a [resume] section and is not for smoke jobs")
    if found:
        print("\n".join(f"blocked: {item}" for item in found))
        return 1
    script = render(job, args.smoke)
    subprocess.run(["bash", "-n"], input=script, text=True, check=True)
    print(script)
    if not args.submit:
        if shutil.which("sbatch"):
            sbatch(script, "--test-only")
            print("dry run: accepted by sbatch --test-only")
        else:
            print("dry run: sbatch not found, only local checks ran")
        return 0
    previous: str | None = None
    for _ in range(args.chain):
        link = [f"--dependency=afterany:{previous}"] if previous else []
        previous = sbatch(script, "--parsable", *link).split(";")[0]
        entry = {"job_id": previous, "name": job["name"], "smoke": args.smoke}
        name = job["name"] + ("-smoke" if args.smoke else "")
        log = f"{project.target() / job['output_dir']}/{name}-{previous}.out"
        ledger.append(entry | {"fingerprint": ledger.fingerprint(job), "log": log})
        print(f"submitted {previous}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
