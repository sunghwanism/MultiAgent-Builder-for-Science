import argparse
import json
import subprocess
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from kit import project
from kit.transcripts import tool_calls

LIMIT_SECONDS = 180


def claude(request: str, skill: str) -> bool:
    options = ["--output-format", "stream-json", "--verbose", "--max-turns", "2"]
    done = subprocess.run(
        ["claude", "-p", request, *options, "--permission-mode", "plan"],
        cwd=project.target(),
        capture_output=True,
        text=True,
        timeout=LIMIT_SECONDS,
    )
    events = [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")]
    if not any(event.get("type") == "assistant" for event in events):
        raise SystemExit(f"claude gave no answer: {(done.stderr or done.stdout).strip()[-300:]}")
    calls = [call for event in events for call in tool_calls(event)]
    return any(tool == "Skill" and given.get("skill") == skill for tool, given in calls)


CLIS = {"claude": claude}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("skill")
    parser.add_argument("--cli", choices=CLIS, required=True)
    args = parser.parse_args()
    cases = tomllib.loads((project.root() / f"skills/{args.skill}/evals.toml").read_text())
    asked = [(text, True) for text in cases["should"]]
    asked += [(text, False) for text in cases["should_not"]]
    with ThreadPoolExecutor(max_workers=4) as pool:
        fired = list(pool.map(lambda case: CLIS[args.cli](case[0], args.skill), asked))
    for (text, wanted), did in zip(asked, fired, strict=True):
        verdict = "pass" if wanted == did else "MISSED" if wanted else "FALSE ALARM"
        print(f"{verdict}: {text}")
    right = sum(wanted == did for (_, wanted), did in zip(asked, fired, strict=True))
    print(f"{right}/{len(asked)} right in {args.cli}, one run each")
    return 0 if right == len(asked) else 1


if __name__ == "__main__":
    raise SystemExit(main())
