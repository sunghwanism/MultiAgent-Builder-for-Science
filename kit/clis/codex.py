import json
import shlex
from typing import Any

from kit.clis import portable
from kit.clis.source import Document, Source
from kit.merge import toml_values

SHOWS_SKILL_DESCRIPTIONS = False


def agent_file(agent: Document) -> str:
    model, _ = portable.MODELS[agent.fields.get("model", "inherit")]
    effort = agent.fields.get("effort")
    values = {
        "name": agent.fields.get("name", agent.name),
        "description": agent.fields["description"],
        "developer_instructions": portable.instructions(agent),
    }
    if model:
        values["model"] = model
    if effort:
        values["model_reasoning_effort"] = portable.EFFORTS[effort]
    tools = {tool.strip() for tool in agent.fields.get("tools", "").split(",")}
    if not tools.intersection({"Edit", "Write"}):
        values["default_permissions"] = "agent-builder-read-only"
    return toml_values(values)


def files(source: Source) -> dict[str, str]:
    files = portable.skill_files(source)
    files |= {f".codex/agents/{agent.name}.toml": agent_file(agent) for agent in source.agents}
    denied = source.policy["deny_command"]
    if denied:
        files[".codex/rules/agent-builder.rules"] = "".join(
            f'prefix_rule(pattern={json.dumps(shlex.split(command))}, decision="forbidden")\n'
            for command in denied
        )
    return files


def mcp_servers(source: Source) -> dict[str, Any]:
    servers = {}
    for name, config in source.mcp.items():
        transport = config.get("type")
        if transport not in (None, "stdio", "http"):
            raise SystemExit(f"MCP server {name}: Codex requires stdio or Streamable HTTP")
        values = {key: value for key, value in config.items() if key not in {"type", "headers"}}
        if "headers" in config:
            values["http_headers"] = config["headers"]
        servers[name] = values
    return servers


def permissions(policy: dict[str, Any]) -> dict[str, Any]:
    reads = dict.fromkeys(policy["deny_read"], "deny")
    writes = {path.removesuffix("/**"): "read" for path in policy["deny_edit"]}
    return {
        "default_permissions": "agent-builder-workspace",
        "permissions": {
            "agent-builder-workspace": {
                "extends": ":workspace",
                "filesystem": {":workspace_roots": writes | reads},
            },
            "agent-builder-read-only": {
                "extends": ":read-only",
                "filesystem": {":workspace_roots": reads},
            },
        },
    }


def settings(source: Source) -> dict[str, dict[str, Any]]:
    policy = source.policy
    edit = policy["after_edit"]
    root = 'cd "$(git rev-parse --show-toplevel)" && '
    checker = root + portable.rule_command(source, "--hook")
    guard = root + portable.rule_command(source, "--guard")
    compaction = policy.get("after_compaction")
    return {
        ".codex/config.toml": {
            **permissions(policy),
            "shell_environment_policy": {"set": policy["environment"]},
            **({"mcp_servers": mcp_servers(source)} if source.mcp else {}),
        },
        ".codex/hooks.json": {
            "hooks": {
                "PostToolUse": portable.group(
                    "apply_patch", portable.handler(checker, edit["timeout"])
                ),
                "PreToolUse": portable.group(
                    "apply_patch", portable.handler(guard, edit["timeout"])
                ),
                "Stop": [{"hooks": [portable.stop(source, "codex", root)]}],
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
