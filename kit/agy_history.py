import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse


def database(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)


def workspaces(encoded: str) -> set[Path]:
    if not encoded:
        return set()
    try:
        values = json.loads(encoded)
    except json.JSONDecodeError:
        return set()
    return (
        {
            Path(unquote(uri.path)).resolve()
            for value in values
            if isinstance(value, str) and (uri := urlparse(value)).scheme == "file"
        }
        if isinstance(values, list)
        else set()
    )


def paths(home: Path, places: set[Path]) -> Iterator[tuple[str, Path, Path]]:
    index = home / "conversation_summaries.db"
    if not index.is_file():
        return
    with closing(database(index)) as connection:
        rows = connection.execute(
            "SELECT conversation_id, workspace_uris FROM conversation_summaries"
        )
        for session, workspace_uris in rows:
            matching = workspaces(workspace_uris).intersection(places)
            if not matching or Path(session).name != session:
                continue
            transcript = home / "brain" / session / ".system_generated/logs/transcript.jsonl"
            storage = home / "conversations" / f"{session}.db"
            if transcript.is_file():
                yield session, transcript, min(matching)
            elif storage.is_file():
                yield session, storage, min(matching)


def varint(data: bytes, start: int) -> tuple[int, int]:
    result = 0
    for shift in range(0, 70, 7):
        byte = data[start]
        start += 1
        result |= (byte & 127) << shift
        if byte < 128:
            return result, start
    raise ValueError("invalid protobuf varint")


def protobuf(data: bytes) -> dict[int, list[Any]]:
    index, result = 0, {}
    while index < len(data):
        key, index = varint(data, index)
        number, kind = divmod(key, 8)
        if kind == 0:
            value, index = varint(data, index)
        else:
            if kind == 2:
                length, index = varint(data, index)
            else:
                length = {1: 8, 5: 4}[kind]
            value = data[index : index + length]
            index += length
            if index > len(data):
                raise ValueError("truncated protobuf field")
        result.setdefault(number, []).append(value)
    return result


def field(data: dict[int, list[Any]], number: int, default: Any = b"") -> Any:
    return data[number][-1] if number in data else default


def message(data: dict[int, list[Any]], number: int) -> dict[int, list[Any]]:
    return protobuf(field(data, number))


def text(data: dict[int, list[Any]], number: int) -> str:
    return field(data, number).decode(errors="replace")


def generic(step: dict, meta: dict) -> dict:
    tool = message(meta, 4)
    name = text(tool, 2)
    if not name:
        return {}
    args = {
        text(item, 1): text(item, 2)
        for raw in message(step, 140).get(1, [])
        if (item := protobuf(raw))
    }
    return {"name": name, "args": args or text(tool, 3)}


def step_record(kind: int, raw: bytes, index: int, fallback: str) -> dict:
    step = protobuf(raw)
    meta = message(step, 5)
    record = {"step_index": index, "created_at": fallback}
    if created := message(meta, 1):
        record["created_at"] = datetime.fromtimestamp(field(created, 1, 0), UTC).isoformat()
    if kind == 14:
        given = message(step, 19)
        body = text(given, 2) or "".join(text(protobuf(item), 1) for item in given.get(3, []))
        return record | {"type": "USER_INPUT", "content": body or text(given, 1)}
    if kind == 15:
        reply = message(step, 20)
        return record | {"type": "PLANNER_RESPONSE", "content": text(reply, 8) or text(reply, 1)}
    tool = generic(step, meta)
    if not tool and kind == 21:
        tool = {"name": "run_command", "args": {"CommandLine": text(message(step, 28), 23)}}
    if not tool and kind == 8:
        read = message(step, 14)
        uri = text(read, 1)
        tool = {"name": "view_file", "args": {"AbsolutePath": unquote(urlparse(uri).path)}}
    return record | {"type": "GENERIC", "tool_calls": [tool]} if tool else {}


def records(path: Path) -> Iterator[dict]:
    fallback = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()
    with closing(database(path)) as connection:
        rows = connection.execute(
            "SELECT idx, step_type, step_payload FROM steps "
            "WHERE step_format=0 AND step_type IN (8, 14, 15, 21, 132) ORDER BY idx"
        )
        for index, kind, payload in rows:
            try:
                record = step_record(kind, payload or b"", index, fallback)
            except (IndexError, KeyError, TypeError, ValueError, OverflowError, OSError):
                continue
            if record:
                yield record
