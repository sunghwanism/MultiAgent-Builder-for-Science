import fnmatch
import re
import shlex
from pathlib import Path
from typing import Any, NamedTuple

PATCH_PATH = re.compile(
    r"^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$", re.MULTILINE
)
SHELL_SEPARATOR = re.compile(r"[;&|\n]+")


class Call(NamedTuple):
    cli: str
    tool: str
    paths: tuple[Path, ...]
    command: str


def call(payload: dict[str, Any]) -> Call:
    cwd = Path(payload.get("cwd") or Path.cwd())
    if "toolCall" in payload:
        record = payload["toolCall"]
        args = record.get("args", {})
        tool = record.get("name", "")
        path = next(
            (args[key] for key in ("Path", "TargetFile", "AbsolutePath") if args.get(key)), ""
        )
        paths = [path] if path else []
        cli, command = "agy", args.get("CommandLine", "")
    else:
        args = payload.get("tool_input", {})
        tool = payload.get("tool_name", "")
        cli, command = ("codex" if tool == "apply_patch" else "claude"), ""
        paths = (
            PATCH_PATH.findall(args.get("command", ""))
            if cli == "codex"
            else [args["file_path"]]
            if args.get("file_path")
            else []
        )
    return Call(cli, tool, tuple(dict.fromkeys((cwd / path).resolve() for path in paths)), command)


def feedback(operation: Call, findings: list[str], guard: bool = False, ask: bool = False) -> dict:
    if not findings:
        return {}
    text = "\n".join(findings)
    if operation.cli == "agy":
        if guard:
            return {"decision": "ask" if ask else "deny", "reason": text}
        return {"overwriteResult": text}
    event = "PreToolUse" if guard else "PostToolUse"
    output = {"hookEventName": event}
    if guard and not ask:
        output |= {"permissionDecision": "deny", "permissionDecisionReason": text}
    else:
        output["additionalContext"] = text
    return {"hookSpecificOutput": output}


def matches(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def commands(script: str) -> list[list[str]]:
    lexer = shlex.shlex(script.replace("\n", ";"), posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    groups: list[list[str]] = [[]]
    for word in lexer:
        if SHELL_SEPARATOR.fullmatch(word):
            groups.append([])
        else:
            groups[-1].append(word)
    return [group for group in groups if group]


def policy_decision(
    operation: Call, target: Path, policy: dict[str, Any]
) -> tuple[list[str], bool]:
    paths = [
        path.relative_to(target).as_posix()
        for path in operation.paths
        if path.is_relative_to(target)
    ]
    read = operation.tool in ("read_file", "view_file")
    options = policy["deny_read" if read else "deny_edit"]
    denied = [
        f"Project policy denies access to {path}." for path in paths if matches(path, options)
    ]
    if operation.command:
        try:
            groups = commands(operation.command)
        except ValueError:
            return ["Project policy could not parse this shell command."], False
        prefixes = [shlex.split(item) for item in policy["deny_command"]]
        denied += [
            f"Project policy denies the command {group[0]}."
            for group in groups
            if any(
                [Path(group[0]).name, *group[1:]][: len(prefix)] == prefix for prefix in prefixes
            )
        ]
    if denied or read:
        return denied, False
    requested = [path for path in paths if matches(path, policy["ask_edit"])]
    if requested and operation.cli == "codex":
        return [f"Obtain explicit approval before editing {', '.join(requested)}."], True
    return [f"Project policy requires approval to edit {path}." for path in requested], True
