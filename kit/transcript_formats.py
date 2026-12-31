import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from kit import agy_history

Entry = dict[str, Any]


def records(file: Path) -> Iterator[Entry]:
    with file.open() as stream:
        for line in stream:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict):
                yield entry


def tool(name: str, **given: Any) -> Entry:
    return {"type": "tool_use", "name": name, "input": given}


def as_text(value: Any) -> list[Entry]:
    return [{"type": "text", "text": value}] if isinstance(value, str) and value else []


def arguments(value: Any) -> Entry:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return {}
    return value if isinstance(value, dict) else {}


def operation(name: str, args: Entry, cwd: Path) -> list[Entry]:
    match name:
        case "exec_command" | "shell" | "shell_command" | "run_command":
            command = args.get("CommandLine", args.get("command"))
            if isinstance(command, list):
                command = " ".join(command)
            return [tool("Bash", command=command)] if command else []
        case "read_file" | "view_file":
            path = next(
                (
                    args[key]
                    for key in ("Path", "AbsolutePath", "path", "file_path")
                    if args.get(key)
                ),
                None,
            )
            return [tool("Read", file_path=str(cwd / path))] if path else []
        case "spawn_agent" | "invoke_subagent":
            agents = args.get("Subagents", [args])
            return [
                tool("Agent", subagent_type=agent.get("agent_type") or agent.get("TypeName") or "")
                for agent in agents
                if isinstance(agent, dict)
            ]
        case _:
            return []


def codex_item(item: Entry, cwd: Path) -> tuple[str, list[Entry]]:
    kind = item.get("type")
    if kind in ("UserMessage", "AgentMessage"):
        role = "user" if kind == "UserMessage" else "assistant"
        content = [block for part in item.get("content", []) for block in as_text(part.get("text"))]
        return role, content
    if kind == "CommandExecution":
        base = Path(item.get("cwd") or cwd)
        parsed = [
            tool("Read", file_path=str(base / part["path"]))
            for part in item.get("parsed_cmd", item.get("commandActions", []))
            if part.get("type") == "read" and part.get("path")
        ]
        return "assistant", operation("shell_command", item, base) + parsed
    if kind == "McpToolCall":
        return "assistant", operation(item.get("tool", ""), arguments(item.get("arguments")), cwd)
    return "assistant", []


def codex_raw(payload: Entry, cwd: Path) -> tuple[str, list[Entry]]:
    kind, role = payload.get("type"), payload.get("role")
    if kind == "message" and role in ("user", "assistant"):
        return role, [
            block for part in payload.get("content", []) for block in as_text(part.get("text"))
        ]
    if kind == "function_call":
        return "assistant", operation(
            payload.get("name", ""), arguments(payload.get("arguments")), cwd
        )
    return "assistant", []


def legacy_records(
    completed: list[tuple[str, list[Entry], str]], raw: list[tuple[str, list[Entry], str]]
) -> Iterator[tuple[str, list[Entry], str]]:
    has_user = any(role == "user" for role, _, _ in completed)
    has_assistant = any(
        role == "assistant" and any(p["type"] == "text" for p in body)
        for role, body, _ in completed
    )
    has_shell = any(part.get("name") == "Bash" for _, body, _ in completed for part in body)
    for role, body, stamp in raw:
        if role == "user":
            if not has_user:
                yield role, body, stamp
            continue
        additions = [
            part
            for part in body
            if (part["type"] == "text" and not has_assistant)
            or (part["type"] == "tool_use" and (part["name"] == "Agent" or not has_shell))
        ]
        if additions:
            yield role, additions, stamp


def codex(path: Path, fallback: str) -> Iterator[tuple[str, list[Entry], str]]:
    cwd = path.parent
    completed: list[tuple[str, list[Entry], str]] = []
    raw: list[tuple[str, list[Entry], str]] = []
    skills: set[tuple[str, str]] = set()
    for record in records(path):
        shape, payload = record.get("type"), record.get("payload", {})
        stamp = record.get("timestamp") or fallback
        if shape in ("session_meta", "turn_context") and payload.get("cwd"):
            cwd = Path(payload["cwd"])
        elif shape == "event_msg" and payload.get("type") == "item_completed":
            item = payload.get("item", {})
            role, content = codex_item(item, cwd)
            if content:
                completed.append((role, content, stamp))
            for part in item.get("content", []):
                if part.get("type") == "skill" and (name := part.get("name")):
                    skills.add((name, stamp))
        elif shape == "response_item":
            role, content = codex_raw(payload, cwd)
            if content:
                raw.append((role, content, stamp))
    completed.extend(legacy_records(completed, raw))
    completed.extend(
        ("assistant", [tool("Skill", skill=name)], stamp) for name, stamp in sorted(skills)
    )
    yield from sorted(completed, key=lambda record: record[2])


def agy(path: Path, fallback: str, cwd: Path) -> Iterator[tuple[str, list[Entry], str]]:
    stream = agy_history.records(path) if path.suffix == ".db" else records(path)
    for record in stream:
        kind = record.get("type")
        stamp = record.get("created_at") or fallback
        if kind == "USER_INPUT":
            yield "user", as_text(record.get("content")), stamp
            continue
        content = as_text(record.get("content")) if kind == "PLANNER_RESPONSE" else []
        for given in record.get("tool_calls") or []:
            content.extend(operation(given.get("name", ""), arguments(given.get("args")), cwd))
        if content:
            yield "assistant", content, stamp
