import json
import re
import tomllib
from collections.abc import Iterator
from typing import Any

START, END = "agent-builder:start", "agent-builder:end"


def markers(name: str) -> tuple[str, str]:
    if name.endswith(".md"):
        return f"<!-- {START} -->", f"<!-- {END} -->"
    return f"# {START}", f"# {END}"


FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")


def markdown_lines(text: str) -> Iterator[tuple[int, str]]:
    fence, start = "", 0
    for line in text.splitlines(keepends=True):
        mark = FENCE.fullmatch(line.rstrip("\r\n"))
        if not fence and mark:
            fence = mark[1]
        elif fence and mark and mark[1].startswith(fence) and not mark[2].strip():
            fence = ""
        elif not fence:
            yield start, line
        start += len(line)


def block_bounds(name: str, text: str) -> tuple[int, int] | None:
    start, end = markers(name)
    markers_pattern = re.compile(rf"(?:{re.escape(start)}|{re.escape(end)})[ \t]*(?:\r?\n|$)")
    if name.endswith(".md"):
        matches = [
            (offset, offset + len(line), line)
            for offset, line in markdown_lines(text)
            if markers_pattern.fullmatch(line)
        ]
    else:
        matches = [
            (match.start(), match.end(), match[0])
            for match in re.finditer(r"(?m)^" + markers_pattern.pattern, text)
        ]
    if not matches:
        return None
    if (
        len(matches) != 2
        or not matches[0][2].startswith(start)
        or not matches[1][2].startswith(end)
    ):
        raise SystemExit(f"{name}: repair the {START} and {END} lines by hand first")
    return matches[0][0], matches[1][1]


def managed_block(name: str, text: str) -> str | None:
    bounds = block_bounds(name, text)
    return text[bounds[0] : bounds[1]] if bounds else None


def outside(name: str, text: str) -> tuple[str, str]:
    bounds = block_bounds(name, text)
    return (text[: bounds[0]], text[bounds[1] :]) if bounds else (text, "")


def with_block(name: str, text: str, block: str) -> str:
    start, end = markers(name)
    before, after = outside(name, text)
    if not block:
        return before + after
    newline = "\r\n" if "\r\n" in text else "\n"
    if before and not before.endswith("\n"):
        before += newline
    middle = newline.join((start, block.strip().replace("\n", newline), end, ""))
    return before + middle + after


def combine(mine: Any, extra: Any) -> Any:
    if isinstance(mine, dict) and isinstance(extra, dict):
        joined = {key: combine(mine[key], extra[key]) for key in mine.keys() & extra.keys()}
        return {**mine, **{k: v for k, v in extra.items() if k not in mine}, **joined}
    if isinstance(mine, list) and isinstance(extra, list):
        return mine + [item for item in extra if item not in mine]
    return mine


def added(mine: Any, extra: Any) -> Any:
    if isinstance(mine, dict) and isinstance(extra, dict):
        fresh = {key: item for key, item in extra.items() if key not in mine}
        nested = {key: added(mine[key], extra[key]) for key in mine.keys() & extra.keys()}
        return fresh | {key: item for key, item in nested.items() if item}
    if isinstance(mine, list) and isinstance(extra, list):
        return [item for item in extra if item not in mine]
    return None


REMOVED = object()


def subtract(whole: Any, extra: Any) -> Any:
    if whole == extra:
        return REMOVED
    if isinstance(whole, dict) and isinstance(extra, dict):
        left = {key: item for key, item in whole.items() if key not in extra}
        nested = {key: subtract(whole[key], extra[key]) for key in whole.keys() & extra.keys()}
        return left | {key: item for key, item in nested.items() if item is not REMOVED}
    if isinstance(whole, list) and isinstance(extra, list):
        return [item for item in whole if item not in extra]
    return whole


def without(whole: dict, extra: dict) -> dict:
    remainder = subtract(whole, extra)
    return {} if remainder is REMOVED else remainder


def toml_key(key: str) -> str:
    return json.dumps(key, ensure_ascii=False)


def toml_value(value: Any) -> str:
    if isinstance(value, dict):
        pairs = (f"{toml_key(key)} = {toml_value(item)}" for key, item in value.items())
        return "{ " + ", ".join(pairs) + " }"
    if isinstance(value, list):
        return "[" + ", ".join(map(toml_value, value)) + "]"
    return json.dumps(value, ensure_ascii=False).replace("\\u007f", "\\u007F")


def toml_values(values: dict[str, Any]) -> str:
    return "".join(f"{toml_key(key)} = {toml_value(item)}\n" for key, item in values.items())


def toml_tables(data: dict[str, Any], path: tuple[str, ...] = ()) -> Iterator:
    scalars = {key: value for key, value in data.items() if not isinstance(value, dict)}
    if scalars:
        yield path, scalars
    for key, value in data.items():
        if isinstance(value, dict):
            yield from toml_tables(value, (*path, key))


TOML_BLOCK = re.compile(rf"\n# {START} toml\n.*?\n# {END} toml\n", re.DOTALL)
TABLE = re.compile(r"(?m)^\s*\[([^\[\]\n]+)\][ \t]*(?:#[^\r\n]*)?(?=\r?$)")


def table_path(header: str) -> tuple[str, ...]:
    keys = []
    table = tomllib.loads(f"[{header}]")
    while table:
        ((key, table),) = table.items()
        keys.append(key)
    return tuple(keys)


def merge_toml(text: str, extra: dict[str, Any], previous: dict[str, Any]) -> tuple[str, dict]:
    mine = TOML_BLOCK.sub("", text)
    if combine(tomllib.loads(mine), previous) != tomllib.loads(text):
        raise ValueError("managed TOML was edited")
    parsed = tomllib.loads(mine)
    fresh = added(parsed, extra)
    result = mine
    for path, values in toml_tables(fresh):
        body = toml_values(values).rstrip("\n")
        if not path:
            result = f"\n# {START} toml\n{body}\n# {END} toml\n" + result
            continue
        header = "[" + ".".join(map(toml_key, path)) + "]"
        existing = next((m for m in TABLE.finditer(result) if table_path(m[1]) == path), None)
        if existing:
            offset = existing.end()
            result = result[:offset] + f"\n# {START} toml\n{body}\n# {END} toml\n" + result[offset:]
        else:
            result += f"\n# {START} toml\n{header}\n{body}\n# {END} toml\n"
    if tomllib.loads(result) != combine(parsed, extra):
        raise ValueError("TOML table cannot be merged without rewriting existing entries")
    return result, fresh
