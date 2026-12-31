import hashlib
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from kit import agy_history, project, transcript_formats

KEY = (
    r"\b(?:sk-[\w-]{16,}|gh[pousr]_\w{20,}|hf_\w{20,}|AKIA[0-9A-Z]{16}|xox[a-z]-[\w-]{10,}"
    r"|github_pat_[\w-]{20,}|AIza[\w-]{35}|sk_live_[\w-]{16,})\b"
)
PRIVATE_KEY = (
    r"-----BEGIN (?P<key_type>[A-Z ]*PRIVATE KEY(?: BLOCK)?)-----"
    r"(?:[\s\S]*?-----END (?P=key_type)-----)?"
)
ASSIGNMENT = (
    r"""(?P<label>(?i:(?:password|token|secret|api_?key)\b)["']?[ \t]*[:=][ \t]*)"""
    r"""(?:"(?!\$\{|<FILL\b)[^"\r\n]{8,}"|'(?!\$\{|<FILL\b)[^'\r\n]{8,}'"""
    r"|(?:(?<==)(?<! =)|(?=[\w~.+/=-]*[\d-]))"
    r"(?!(?:[A-Za-z_]\w*\.)+[A-Za-z_]\w*\b)[\w~.+/=-]{8,}(?=$|[\s,;)}\]&]))"
)
BEARER = r"(?i:\bBearer[ \t]+)[\w~.+/=-]{8,}"
SECRET = re.compile("|".join((PRIVATE_KEY, ASSIGNMENT, BEARER, KEY)))

COMMAND = re.compile(r"<command-name>/([\w:-]+)</command-name>")

Entry = dict[str, Any]


def mask(text: str) -> str:
    return SECRET.sub(lambda match: (match["label"] or "") + "[secret]", text)


def folders() -> list[Path]:
    home = Path.home() / ".claude/projects"
    places = {project.root(), project.target()}
    return sorted(home / re.sub(r"[^A-Za-z0-9]", "-", str(place)) for place in places)


@dataclass(frozen=True)
class Session:
    cli: str
    stem: str
    path: Path
    cwd: Path

    def stat(self) -> os.stat_result:
        return self.path.stat()

    def subagents(self) -> list[Path]:
        if self.cli == "claude":
            return sorted((self.path.parent / self.path.stem / "subagents").glob("*.jsonl"))
        return []


def codex_paths(home: Path, places: set[Path]) -> Iterator[tuple[str, Path, Path]]:
    for folder in ("sessions", "archived_sessions"):
        for path in (home / folder).rglob("rollout-*.jsonl"):
            first = next(transcript_formats.records(path), {})
            if first.get("type") != "session_meta":
                continue
            payload = first.get("payload", {})
            cwd = Path(payload.get("cwd") or "/").resolve()
            if cwd in places:
                yield payload.get("id") or path.stem, path, cwd


def unique_id(cli: str, session: str, used: set[str]) -> str:
    number = int(hashlib.sha256(f"{cli}:{session}".encode()).hexdigest()[:8], 16)
    while (prefix := f"{number % (1 << 32):08x}") in used:
        number += 1
    used.add(prefix)
    return f"{prefix}-{session}"


def newest_first() -> list[Session]:
    found = [
        Session("claude", file.stem, file, project.target())
        for folder in folders()
        for file in folder.glob("*.jsonl")
    ]
    used = {item.stem[:8] for item in found}
    project_root, target = project.root(), project.target()
    places = {project_root, target}
    codex_home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    agy_home = Path.home() / ".gemini/antigravity-cli"
    sources = [
        ("codex", list(codex_paths(codex_home, places))),
        ("agy", list(agy_history.paths(agy_home, places))),
    ]
    for cli, sessions in sources:
        seen: set[str] = set()
        for sid, path, cwd in sorted(sessions):
            if sid not in seen:
                found.append(Session(cli, unique_id(cli, sid, used), path, cwd))
                seen.add(sid)
    return sorted(found, key=lambda file: file.stat().st_mtime, reverse=True)


def converted(file: Session) -> Iterator[Entry]:
    fallback = datetime.fromtimestamp(file.stat().st_mtime, UTC).isoformat()
    records = (
        transcript_formats.codex(file.path, fallback)
        if file.cli == "codex"
        else transcript_formats.agy(file.path, fallback, file.cwd)
    )
    for index, (role, content, stamp) in enumerate(records):
        if content:
            yield {
                "type": role,
                "timestamp": stamp,
                "uuid": f"{file.cli}:{file.stem}:{index}",
                "message": {"content": content},
            }


def entries(file: Session | Path, seen: set[str]) -> Iterator[Entry]:
    if isinstance(file, Session) and file.cli != "claude":
        records = converted(file)
    else:
        records = transcript_formats.records(file.path if isinstance(file, Session) else file)
    for entry in records:
        if "uuid" in entry:
            if entry["uuid"] in seen:
                continue
            seen.add(entry["uuid"])
        yield entry


def texts(content: Any) -> list[str]:
    if isinstance(content, str):
        return [content]
    return [block["text"] for block in content if block["type"] == "text"]


def human_texts(entry: Entry) -> list[str]:
    attachment = entry.get("attachment", {})
    if attachment.get("type") == "queued_command" and attachment.get("humanTurn"):
        return texts(attachment["prompt"])
    injected = entry.get("isMeta") or entry.get("isCompactSummary")
    if entry.get("type") == "user" and not injected:
        return texts(entry["message"].get("content", ""))
    return []


def tool_calls(entry: Entry) -> Iterator[tuple[str, dict[str, Any]]]:
    if entry.get("type") == "assistant":
        for block in entry["message"]["content"]:
            if block["type"] == "tool_use":
                yield block["name"], block["input"]
