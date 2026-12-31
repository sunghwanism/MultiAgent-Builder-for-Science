import json
from typing import Any

from kit.clis import portable
from kit.clis.source import Document, Source

SHOWS_SKILL_DESCRIPTIONS = True

TOOLS = {
    "Bash": "run_command",
    "Read": "read_file",
    "Edit": "edit_file",
    "Write": "write_file",
    "WebSearch": "search_web",
}
EDITS = "edit_file|write_file|replace_file_content|multi_replace_file_content|write_to_file"


def agent_file(agent: Document) -> str:
    _, model = portable.MODELS[agent.fields.get("model", "inherit")]
    fields: dict[str, Any] = {
        "name": agent.fields.get("name", agent.name),
        "description": agent.fields["description"],
        "subagent": True,
        "mainAgent": False,
        "model": model,
    }
    tools = [
        TOOLS[tool.strip()]
        for tool in agent.fields.get("tools", "").split(",")
        if tool.strip() in TOOLS
    ]
    if tools:
        fields["tools"] = [*tools, "send_message"]
    if skills := agent.fields.get("skills"):
        fields["skills"] = [f"//.agents/skills/{skill}" for skill in skills]
    front = "\n".join(
        f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in fields.items()
    )
    return f"---\n{front}\n---\n\n{portable.instructions(agent)}"


def files(source: Source) -> dict[str, str]:
    return (
        portable.skill_files(source)
        | portable.scoped_rules(source)
        | {f".agents/agents/{agent.name}.md": agent_file(agent) for agent in source.agents}
    )


def settings(source: Source) -> dict[str, dict[str, Any]]:
    edit = source.policy["after_edit"]
    check = portable.handler(portable.rule_command(source, "--hook", agy=True), edit["timeout"])
    guard = portable.handler(portable.rule_command(source, "--guard", agy=True), edit["timeout"])
    return {
        ".agents/hooks.json": {
            "agent-builder": {
                "Stop": [portable.stop(source, "agy")],
                "PostToolUse": portable.group(EDITS, check),
                "PreToolUse": portable.group(EDITS + "|read_file|view_file|run_command", guard),
            },
        },
        **({".agents/mcp_config.json": {"mcpServers": source.mcp}} if source.mcp else {}),
    }
