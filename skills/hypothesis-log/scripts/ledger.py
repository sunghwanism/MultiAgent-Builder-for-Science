import json
import re
from hashlib import sha256
from pathlib import Path
from typing import Any

from kit import project
from kit.experiment import BASELINE, best_of

COLUMNS = [
    "#",
    "date",
    "stage",
    "seed",
    "what was run",
    "primary",
    "gain",
    "guardrails",
    "evidence",
    "baseline",
    "artifacts",
]
FROZEN = ["claim", "change", "held_fixed", "refuted_if", "primary", "guardrails"]


def folder() -> Path:
    return project.path("hypotheses")


def find(key: str) -> Path:
    if not re.fullmatch(r"H\d{3,}", key):
        raise SystemExit("expected a hypothesis ID such as H001")
    matches = sorted(folder().glob(f"{key}-*.md"))
    if len(matches) != 1:
        raise SystemExit(f"{key}: expected one file, found {len(matches)}")
    return matches[0]


def cell(text: Any) -> str:
    return str(text).replace("|", "/").replace("\n", " ")


def read(path: Path) -> dict[str, Any]:
    _, head, body = path.read_text().split("---\n", 2)
    note = {k: json.loads(v) for k, v in (line.split(": ", 1) for line in head.splitlines())}
    runs = body.split("\n## Runs\n", 1)[1].split("\n## Result\n", 1)[0]
    rows = [line for line in runs.splitlines() if re.match(r"\| \d+ \|", line)]
    note["runs"] = []
    for row in rows:
        values = [part.strip() for part in row.strip("|").split("|")]
        if len(values) in (len(COLUMNS) - 2, len(COLUMNS) - 1):
            values.extend(["-"] * (len(COLUMNS) - len(values)))
        note["runs"].append(dict(zip(COLUMNS, values, strict=True)))
    note["notes"] = body.split("## Notes\n", 1)[1].strip()
    if note["runs"] and note["frozen"] != freeze(note):
        raise SystemExit(f"{note['id']}: the plan changed after a run; open a new hypothesis")
    return note


def freeze(note: dict[str, Any]) -> str:
    keys = [*FROZEN, *(key for key in (BASELINE, "exploration") if key in note)]
    return sha256(json.dumps([note[key] for key in keys]).encode()).hexdigest()[:12]


def display_status(note: dict[str, Any]) -> str:
    if note["status"] == "supported" and not note.get("reviewed_by"):
        return "supported, not reviewed"
    return note["status"]


def exploration_plan(search: dict[str, Any]) -> list[str]:
    lines = [f"- Exploration: {best_of(search)} in {search['batch']} (try {search['selected']})"]
    if split := search.get("confirm_split"):
        lines.append(f"- Confirmation split: {split}")
    if reason := search.get("same_split_reason"):
        lines.append(f"- Same-split exception: {reason}")
    if search.get("splits_unknown"):
        lines.append("- Splits were not recorded for older tries. Sample overlap is unknown.")
    if search.get("kinds_unknown"):
        lines.append("- Exploration kinds were not recorded for older tries.")
    if untried := search.get("untried"):
        lines.append(f"- Untried kinds: {', '.join(untried)}. {search['untried_reason']}")
    if reason := search.get("ceiling_reason"):
        lines.append(f"- Exploration ceiling exception: {reason}")
    if reason := search.get("rescore_reason"):
        lines.append(f"- Re-score exception: {reason}")
    return lines


def render(note: dict[str, Any]) -> str:
    primary = note["primary"]
    head = {k: v for k, v in note.items() if k not in ("runs", "notes")}
    lines = ["---", *(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in head.items()), "---"]
    lines += [f"# {note['id']} {note['title']}", "", f"**Status:** {display_status(note)}", ""]
    lines += ["## Hypothesis", "", note["claim"], "", "## Plan", ""]
    lines += [f"- Change: {note['change']}", f"- Held fixed: {note['held_fixed']}"]
    if base := note.get(BASELINE):
        share = f" ({base['budget_share']:.0%} of budget)" if "budget_share" in base else ""
        lines.append(f"- Baseline command: `{base['command']}`{share}")
    if search := note.get("exploration"):
        lines.extend(exploration_plan(search))
    lines += [f"- Refuted if: {note['refuted_if']}", "", "## Success criterion", ""]
    lines.append(
        f"- {primary['name']}: {primary['direction']}, baseline {primary['baseline']}, "
        f"gain of at least {primary['minimum_gain']}"
    )
    lines += [f"- {g['name']}: {g['kind']} {g['limit']}" for g in note["guardrails"]]
    lines += ["", "## Runs", "", "| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
    lines += ["| " + " | ".join(cell(run[c]) for c in COLUMNS) + " |" for run in note["runs"]]
    lines += ["", "## Result", "", note["result"] or "Not concluded.", ""]
    if reviewer := note.get("reviewed_by"):
        lines.append(f"- Reviewed by: {reviewer}")
    if finding := note.get("review_finding"):
        lines.append(f"- Review finding: {finding}")
    lines += [f"- Test result: {result}" for result in note.get("test_results", [])]
    lines += ["**Lesson:** " + (note["lesson"] or "Not concluded."), "", "## Notes", ""]
    return "\n".join([*lines, note["notes"]]).rstrip() + "\n"


def write(path: Path, note: dict[str, Any]) -> None:
    if not note["runs"]:
        note["frozen"] = freeze(note)
    path.write_text(render(note))
    write_index()


def render_index() -> str:
    files = sorted(folder().glob("H*-*.md"))
    rows = ["# Hypotheses", ""]
    if files:
        rows += ["Generated by hypothesis.py. Use that script to update this index.", ""]
    rows += [
        "| id | status | hypothesis | runs | lesson |",
        "|---|---|---|---|---|",
    ]
    for file in files:
        item = read(file)
        link = f"[{item['id']}]({file.name})"
        cells = [
            link,
            display_status(item),
            cell(item["claim"]),
            len(item["runs"]),
            cell(item["lesson"]),
        ]
        rows.append("| " + " | ".join(map(str, cells)) + " |")
    return "\n".join(rows) + "\n"


def write_index() -> None:
    folder().mkdir(parents=True, exist_ok=True)
    (folder() / "INDEX.md").write_text(render_index())
