import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path

from code_graph import CODE_DIR, WIKILINK, atomic_write, digest, load_json, write_json

FOLDER = "Knowledge"
TYPES = {"goal", "concept", "decision", "constraint", "open-question"}
FRONT = re.compile(r"\A---\n(.*?)\n---(?:\n|\Z)", re.DOTALL)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
WORD = re.compile(r"[^\W_]+", re.UNICODE)
STOP = {"the", "and", "are", "how", "what", "where", "when", "which", "does", "with", "for"}
FILE_NAME = re.compile(r'[^/\\<>:"|?*#^\[\]\x00-\x1f]+')
MAX_NOTE_EXCERPT = 12_000
RECALL_NOTES = 4
RECALL_EXCERPT = 300


def frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = FRONT.match(text)
    fields: dict[str, str] = {}
    if match is None:
        return fields, text
    for line in match[1].splitlines():
        key, separator, value = line.partition(":")
        if not separator or line[:1].isspace():
            continue
        value = value.strip()
        if value.startswith('"'):
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                value = ""
        elif value.startswith("'") and value.endswith("'"):
            value = value[1:-1].replace("''", "'")
        fields[key] = value if isinstance(value, str) else ""
    return fields, text[match.end() :]


def markdown_body(text: str) -> str:
    active = ""
    lines = []
    for line in text.splitlines():
        match = FENCE.match(line)
        if match and not active:
            active = match[1]
        elif match and match[1].startswith(active) and not line[match.end() :].strip():
            active = ""
        elif not active:
            lines.append(re.sub(r"`+[^`]+`+", "", line))
    return "\n".join(lines)


def note(vault: Path, name: str, kind: str, source: str, body: str) -> tuple[Path, str]:
    if not FILE_NAME.fullmatch(name) or name.strip(" .") != name:
        raise SystemExit(f"Invalid knowledge note name: {name!r}")
    if kind not in TYPES or not source.strip() or not body.strip():
        raise SystemExit(f"{name}: supply a valid type, source and body")
    header = [
        "---",
        f"type: {kind}",
        f"source: {json.dumps(source, ensure_ascii=False)}",
        f"updated: {date.today().isoformat()}",
        "---",
    ]
    return vault / FOLDER / f"{name}.md", "\n".join([*header, "", body.strip(), ""])


def folder(vault: Path) -> Path:
    path = vault / FOLDER
    if path.is_symlink():
        raise SystemExit(f"Refusing a symlink as the knowledge directory: {path}")
    return path


def ensure_goal(vault: Path, goal: str, previous: dict, graph_canvas: bool) -> str:
    home = folder(vault)
    name = "Project Goal"
    if previous.get("vault") == str(vault) and previous.get("goal") == goal:
        name = previous["goal_note"]
    elif (home / f"{name}.md").exists():
        name = f"{name} - {digest(goal.encode())[:10]}"
    quoted_goal = goal.replace("[[", r"\[[")
    body = f"# {name}\n\n{quoted_goal}"
    if graph_canvas:
        body += f"\n\n[[{CODE_DIR}/graph.canvas|Code graph]]"
    path, text = note(vault, name, "goal", "Goal supplied by the user", body)
    try:
        atomic_write(path, text.encode(), replace=False)
    except FileExistsError:
        if path.is_symlink() or not path.is_file():
            raise SystemExit(f"Cannot create a goal note at {path}") from None
    return name


def new_notes(vault: Path, source: Path | None) -> dict[Path, str]:
    if source is None:
        return {}
    items = load_json(source)
    if not isinstance(items, list):
        raise SystemExit("--notes must contain a JSON array of name, type, source and body objects")
    notes: dict[Path, str] = {}
    names: set[str] = set()
    for item in items:
        keys = ("name", "type", "source", "body")
        if not isinstance(item, dict) or not all(isinstance(item.get(key), str) for key in keys):
            raise SystemExit("Each note must provide name, type, source and body strings")
        path, text = note(vault, *(item[key] for key in keys))
        if path.exists() or path.is_symlink() or path.name.casefold() in names:
            raise SystemExit(f"Knowledge note already exists: {path}")
        names.add(path.name.casefold())
        notes[path] = text
    return notes


def link_targets(vault: Path, pending: dict[Path, str]) -> dict[str, list[Path]]:
    targets = defaultdict(list)
    for path in sorted(set(vault.rglob("*")) | pending.keys()):
        parts = path.relative_to(vault).parts
        if path.resolve() != path or any(part.startswith(".") for part in parts):
            continue
        if path not in pending and not path.is_file():
            continue
        rel = path.relative_to(vault).as_posix()
        keys = {rel, path.name}
        if path.suffix == ".md":
            keys |= {rel[:-3], path.stem}
        for key in keys:
            targets[key.casefold()].append(path)
    return targets


def has_anchor(text: str, anchor: str) -> bool:
    body = markdown_body(frontmatter(text)[1])
    if anchor.startswith("^"):
        return any(
            line.rstrip().endswith(f" {anchor}") or line == anchor for line in body.splitlines()
        )
    headings = re.findall(r"(?m)^ {0,3}#{1,6}[ \t]+(.+?)\s*#*\s*$", body)
    return anchor.casefold() in {heading.casefold() for heading in headings}


def resolve_link(path: Path, link: str, vault: Path, targets: dict[str, list[Path]]) -> Path | None:
    if not link:
        return path
    normalized = link.removeprefix("/")
    relative = (path.parent / normalized).resolve()
    if relative.is_relative_to(vault):
        exact = relative.relative_to(vault).as_posix().casefold()
        matches = targets.get(exact, [])
        if len(matches) == 1:
            return matches[0]
    matches = targets.get(normalized.casefold(), [])
    return matches[0] if len(matches) == 1 else None


def note_errors(
    path: Path,
    fields: dict[str, str],
    body: str,
    vault: Path,
    targets: dict[str, list[Path]],
    pending: dict[Path, str],
) -> list[str]:
    problems: list[str] = []
    if fields.get("type") not in TYPES:
        problems.append("missing or invalid type")
    if fields.get("source", "").strip().casefold() in {"", "null", "none", "~"}:
        problems.append("missing source")
    try:
        date.fromisoformat(fields.get("updated", ""))
    except ValueError:
        problems.append("missing or invalid updated date")
    for link in WIKILINK.findall(body):
        target, _, anchor = link.partition("|")[0].partition("#")
        destination = resolve_link(path, target.strip(), vault, targets)
        if destination is None or (
            anchor
            and (
                destination.suffix != ".md"
                or not has_anchor(
                    pending[destination]
                    if destination in pending
                    else destination.read_text(encoding="utf-8"),
                    anchor.strip(),
                )
            )
        ):
            problems.append(f"dead or ambiguous link [[{link}]]")
    return [f"{path.relative_to(vault)}: {problem}" for problem in problems]


def index(vault: Path, index_file: Path, notes_file: Path | None = None) -> int:
    home = folder(vault)
    pending = new_notes(vault, notes_file)
    targets = link_targets(vault, pending)
    entries = []
    errors = []
    for path in sorted(set(home.rglob("*.md")) | pending.keys()):
        if path.resolve() != path:
            continue
        text = pending[path] if path in pending else path.read_text(encoding="utf-8")
        fields, body = frontmatter(text)
        body = markdown_body(body)
        errors.extend(note_errors(path, fields, body, vault, targets, pending))
        entries.append(
            {
                "note": path.relative_to(vault).as_posix(),
                "type": fields.get("type", ""),
                "source": fields.get("source", ""),
                "body": body[:MAX_NOTE_EXCERPT],
            }
        )
    if errors:
        raise SystemExit("\n".join(errors))
    for path, text in pending.items():
        atomic_write(path, text.encode(), replace=False)
    write_json(index_file, entries)
    return len(entries)


def words(text: str) -> set[str]:
    return {word for word in WORD.findall(text.casefold()) if len(word) > 1 and word not in STOP}


def recall(index_file: Path, question: str) -> list[str]:
    if not index_file.is_file():
        return []
    terms = words(question)
    ranked = []
    for entry in load_json(index_file):
        title = words(f"{Path(entry['note']).stem} {entry['type']}")
        body = entry["body"]
        score = 3 * len(terms & title) + len(terms & words(f"{body} {entry['source']}"))
        if score:
            ranked.append((-score, entry["note"], entry))
    results = []
    for _, name, entry in sorted(ranked, key=lambda item: item[:2])[:RECALL_NOTES]:
        lines = [
            line.strip()
            for line in entry["body"].splitlines()
            if line.strip() and not line.lstrip().startswith(("#", "[["))
        ]
        excerpt = max(lines, key=lambda line: len(terms & words(line)), default="")
        citation = " ".join(entry["source"].split())[:160]
        results.append(
            f"- {name} ({entry['type']}, source: {citation}): {excerpt[:RECALL_EXCERPT]}"
        )
    return results
