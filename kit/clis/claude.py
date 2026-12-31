from typing import Any

from kit.clis import portable
from kit.clis.source import Source

SHOWS_SKILL_DESCRIPTIONS = True

SETTINGS = ".claude/settings.json"


def files(source: Source) -> dict[str, str]:
    found = {f".claude/skills/{skill.name}/SKILL.md": skill.text for skill in source.skills}
    found |= {f".claude/agents/{agent.name}.md": agent.text for agent in source.agents}
    found |= {
        f".claude/rules/{rule.name}.md": rule.text
        for rule in source.rules
        if "paths" in rule.fields
    }
    found |= {f".claude/workflows/{flow.name}.js": flow.text for flow in source.workflows}
    found |= {f".claude/output-styles/{style.name}.md": style.text for style in source.styles}
    return found


def settings(source: Source) -> dict[str, dict[str, Any]]:
    policy = source.policy
    edit = policy["after_edit"]
    root = 'cd "$CLAUDE_PROJECT_DIR" && '
    check = root + edit["command"]
    compaction = policy.get("after_compaction")
    style = {"outputStyle": source.styles[0].fields["name"]} if source.styles else {}
    return {
        **({".mcp.json": {"mcpServers": source.mcp}} if source.mcp else {}),
        SETTINGS: {
            **style,
            "env": policy["environment"],
            "permissions": {
                "ask": [f"Edit(/{path})" for path in policy["ask_edit"]],
                "deny": [
                    *(f"Read({path})" for path in policy["deny_read"]),
                    *(f"Edit(/{path})" for path in policy["deny_edit"]),
                    *(f"Bash({command} *)" for command in policy["deny_command"]),
                ],
            },
            "hooks": {
                "PostToolUse": [
                    {
                        "matcher": "Edit|Write",
                        "hooks": [
                            {"type": "command", "command": check, "timeout": edit["timeout"]}
                        ],
                    }
                ],
                "Stop": [{"hooks": [portable.stop(source, "claude", root)]}],
                **(
                    {
                        "SessionStart": portable.group(
                            "compact", portable.handler(portable.reminder(compaction["say"]))
                        )
                    }
                    if compaction
                    else {}
                ),
            },
        },
    }
