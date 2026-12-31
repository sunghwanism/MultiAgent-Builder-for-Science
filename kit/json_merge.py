import json
import re
from typing import Any, NamedTuple

DECODER = json.JSONDecoder()
SPACE = re.compile(r"\s*")


class Item(NamedTuple):
    key: Any
    start: int
    value: int
    end: int


def next_token(text: str, start: int) -> int:
    match = SPACE.match(text, start)
    return match.end() if match else start


def children(text: str, start: int, mapping: bool) -> tuple[list[Item], list[int], int]:
    start = next_token(text, start + 1)
    items: list[Item] = []
    commas: list[int] = []
    while text[start] not in "]}":
        value = start
        key: Any = len(items)
        if mapping:
            key, end = DECODER.raw_decode(text, start)
            value = next_token(text, next_token(text, end) + 1)
        _, end = DECODER.raw_decode(text, value)
        items.append(Item(key, start, value, end))
        start = next_token(text, end)
        if text[start] == ",":
            commas.append(start)
            start = next_token(text, start + 1)
    return items, commas, start


def encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def item_updates(text: str, start: int, previous: Any, current: Any) -> list[tuple[int, int, str]]:
    mapping = isinstance(previous, dict)
    items, commas, close = children(text, start, mapping)
    if mapping:
        retained = set(previous) & set(current)
        additions = [
            f"{encode(key)}:{encode(value)}"
            for key, value in current.items()
            if key not in previous
        ]
        changes = [
            edit
            for item in items
            if item.key in retained
            for edit in updates(text, item.value, previous[item.key], current[item.key])
        ]
    else:
        retained = set()
        additions = []
        remaining = list(current)
        for item in items:
            value = previous[item.key]
            if value in remaining:
                remaining.remove(value)
                retained.add(item.key)
        additions = [encode(value) for value in remaining]
        changes = []
    kept = [index for index, item in enumerate(items) if item.key in retained]
    for index, item in enumerate(items):
        if index not in kept:
            changes.append((item.start, item.end, ""))
    keep_commas = set(kept[:-1])
    changes.extend((comma, comma + 1, "") for i, comma in enumerate(commas) if i not in keep_commas)
    if additions:
        suffix = ("," if kept else "") + ",".join(additions)
        changes.append((close, close, suffix))
    return changes


def updates(text: str, start: int, previous: Any, current: Any) -> list[tuple[int, int, str]]:
    if previous == current:
        return []
    if type(previous) is type(current) and isinstance(previous, (dict, list)):
        return item_updates(text, start, previous, current)
    _, end = DECODER.raw_decode(text, start)
    return [(start, end, encode(current))]


def preserve(text: str, previous: dict, current: dict) -> str:
    if not text:
        return json.dumps(current, indent=2, ensure_ascii=False) + "\n" if current else ""
    for start, end, value in sorted(
        updates(text, next_token(text, 0), previous, current), reverse=True
    ):
        text = text[:start] + value + text[end:]
    return text
