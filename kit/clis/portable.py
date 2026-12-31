import json
import shlex
from pathlib import PurePosixPath

from kit.clis.source import Document, Source

MODELS = {
    "opus": ("gpt-6.2-sol", "pro"),
    "sonnet": ("gpt-6-luna", "flash"),
    "haiku": ("gpt-6-luna", "flash"),
    "fable": ("gpt-6.2-sol", "pro"),
    "inherit": (None, "inherit"),
}
EFFORTS = {"low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh", "max": "xhigh"}


def skill_files(source: Source) -> dict[str, str]:
    return {f".agents/skills/{skill.name}/SKILL.md": skill.text for skill in source.skills}


def instructions(agent: Document) -> str:
    skills = agent.fields.get("skills", [])
    paths = ", ".join(f"`.agents/skills/{name}/SKILL.md`" for name in skills)
    return (
        f"Before working, read {paths} from the project root.\n\n{agent.body}"
        if paths
        else agent.body
    )


def handler(command: str, timeout: int | None = None) -> dict:
    return {"type": "command", "command": command} | ({"timeout": timeout} if timeout else {})


def group(matcher: str, hook: dict) -> list[dict]:
    return [{"matcher": matcher, "hooks": [hook]}]


def stop(source: Source, cli: str, root: str = "") -> dict:
    command = rule_command(source, f"--stop-{cli}", agy=cli == "agy")
    return handler(root + command, 10)


def rule_command(source: Source, option: str, agy: bool = False) -> str:
    builder = PurePosixPath(source.prefix or ".")
    if agy:
        builder = PurePosixPath("..") / builder
    return shlex.join(
        [
            "uv",
            "run",
            "-q",
            *(["--no-sync"] if option.startswith("--stop-") else []),
            "--project",
            str(builder),
            "python",
            str(builder / "rules/check.py"),
            option,
        ]
    )


def reminder(text: str) -> str:
    return shlex.join(["printf", "%s\n", text])


def scoped_rules(source: Source) -> dict[str, str]:
    return {
        f".agents/rules/{rule.name}.md": (
            "---\ntrigger: glob\nglobs: "
            + json.dumps(", ".join(rule.fields["paths"]))
            + "\n---\n\n"
            + rule.body
        )
        for rule in source.rules
        if "paths" in rule.fields
    }
