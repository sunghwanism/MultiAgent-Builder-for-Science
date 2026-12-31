import json
import re
import sqlite3

SCRIPT = "skills/compact-docs/scripts/transcript.py"


def test_outline_lists_only_unsaved_turns_across_sessions(workspace):
    home = workspace.root / "test-home"
    target = workspace.root / "project"
    config = workspace.root / "project.toml"
    config.write_text(config.read_text().replace('root = "."', 'root = "project"'))
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(target.resolve()))
    for session in ("abcdefgh", "ijklmnop", "qrstuvwx"):
        turns = [
            {"type": "user", "message": {"content": f"{session} asked"}},
            {"type": "assistant", "message": {"content": f"{session} answered"}},
        ]
        workspace.write(
            f"test-home/.claude/projects/{slug}/{session}.jsonl",
            "\n".join(map(json.dumps, turns)),
        )
    workspace.write(
        "project/docs/themes/first.md",
        "# Decision\n\n## Sources\n\n- abcdefgh: turns 1\n- qrstuvwx: turns 1-2\n",
    )
    done = workspace.run(SCRIPT, "outline", HOME=str(home), CODEX_HOME=str(home / ".codex"))
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    assert lines[0] == f"Themes directory: {target / 'docs/themes'}"
    assert any(line.startswith("session abcdefgh") for line in lines)
    assert any(line.startswith("session ijklmnop") for line in lines)
    assert sum("unsaved turns in" in line for line in lines) == 2
    chosen = workspace.run(
        SCRIPT, "outline", "--session", "ijkl", HOME=str(home), CODEX_HOME=str(home / ".codex")
    )
    assert "1 human: ijklmnop asked\n2 agent: ijklmnop answered" in chosen.stdout
    assert "qrstuvwx" not in done.stdout


def test_requests_include_messages_sent_mid_turn_and_hide_secrets(workspace):
    def said(role, text, **extra):
        message = {"content": [{"type": "text", "text": text}]}
        return {"type": role, "message": message, **extra}

    queued = {"type": "queued_command", "humanTurn": True}
    queued["prompt"] = [{"type": "text", "text": "always answer in Korean"}]
    entries = [
        said("user", "use key sk-" + "a" * 20),
        said("assistant", "done"),
        said("user", "<system-reminder>noise</system-reminder>"),
        said("user", "injected", isMeta=True),
        said("user", "old summary", isCompactSummary=True),
        {"type": "attachment", "attachment": queued},
        said("assistant", "from a subagent", isSidechain=True),
    ]
    home = workspace.root / "home"
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(workspace.root.resolve()))
    lines = "\n".join(map(json.dumps, entries))
    workspace.write(f"home/.claude/projects/{slug}/abcd1234.jsonl", lines)
    listed = workspace.run(SCRIPT, "requests", HOME=str(home)).stdout.splitlines()
    assert listed == ["abcd1234#1: use key [secret]", "abcd1234#3: always answer in Korean"]
    picked = workspace.run(SCRIPT, "pick", "--turns", "2-3", HOME=str(home)).stdout
    assert "done" in picked and "Korean" in picked and "secret" not in picked


def test_all_cli_history_only_reads_selected_workspaces(workspace, tmp_path):
    home = tmp_path / "isolated"
    codex_home = home / ".codex"
    stamp = "2026-01-01T00:00:00Z"
    session_id = "abcdefab-1234-1234-1234-123456789012"
    user_item = {"type": "UserMessage", "content": [{"type": "text", "text": "Codex request"}]}
    shell = {"type": "CommandExecution", "command": "git diff", "parsed_cmd": []}
    transcript_data = [
        {"type": "session_meta", "payload": {"id": session_id, "cwd": str(workspace.root)}},
        {
            "type": "response_item",
            "payload": {
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": "Codex request"}],
            },
        },
        *(
            {"type": "event_msg", "payload": {"type": "item_completed", "item": item}}
            for item in (user_item, shell)
        ),
    ]
    workspace.write(
        "isolated/.codex/sessions/2026/01/01/rollout-test.jsonl",
        "\n".join(json.dumps(row | {"timestamp": stamp}) for row in transcript_data),
    )
    workspace.write(
        "isolated/.codex/sessions/rollout-foreign.jsonl",
        json.dumps({"type": "session_meta", "payload": {"cwd": str(tmp_path.parent)}})
        + "\n"
        + json.dumps(transcript_data[1]).replace("Codex request", "foreign request"),
    )
    agy = home / ".gemini/antigravity-cli"
    agy.mkdir(parents=True)
    with sqlite3.connect(agy / "conversation_summaries.db") as db:
        db.execute(
            "CREATE TABLE conversation_summaries (conversation_id TEXT, workspace_uris TEXT)"
        )
        db.execute(
            "INSERT INTO conversation_summaries VALUES (?, ?)",
            (
                session_id,
                json.dumps([workspace.root.as_uri()]),
            ),
        )
    workspace.write(
        f"isolated/.gemini/antigravity-cli/brain/{session_id}/.system_generated/logs/transcript.jsonl",
        "\n".join(
            json.dumps(row | {"created_at": stamp})
            for row in [
                {"type": "USER_INPUT", "content": "Antigravity request"},
                {
                    "type": "PLANNER_RESPONSE",
                    "tool_calls": [{"name": "run_command", "args": {"CommandLine": "git diff"}}],
                },
            ]
        ),
    )
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(workspace.root.resolve()))
    workspace.write(
        f"isolated/.claude/projects/{slug}/{session_id}.jsonl",
        "\n".join(
            json.dumps(row)
            for row in [
                {"type": "user", "message": {"content": "Claude request"}},
                {
                    "type": "assistant",
                    "message": {
                        "content": [
                            {"type": "tool_use", "name": "Bash", "input": {"command": "git diff"}}
                        ]
                    },
                },
            ]
        ),
    )
    env = {"HOME": str(home), "CODEX_HOME": str(codex_home)}
    done = workspace.run(SCRIPT, "requests", **env)
    assert done.returncode == 0, done.stderr
    assert done.stdout.count("Codex request") == done.stdout.count("Antigravity request") == 1
    assert "Claude request" in done.stdout and "foreign request" not in done.stdout
    assert len({line[:8] for line in done.stdout.splitlines()}) == 3
    habits = workspace.run("skills/capture-requests/scripts/habits.py", "find", **env)
    assert habits.returncode == 0, habits.stderr
    assert "3 times in 3 sessions: git diff" in habits.stdout


def test_agy_db_only_session_preserves_turns(workspace):
    home = workspace.root / "test-home"
    app = home / ".gemini/antigravity-cli"
    store = app / "conversations/12345678-synthetic.db"
    store.parent.mkdir(parents=True)
    with sqlite3.connect(app / "conversation_summaries.db") as db:
        db.execute(
            "CREATE TABLE conversation_summaries (conversation_id TEXT, workspace_uris TEXT)"
        )
        db.execute(
            "INSERT INTO conversation_summaries VALUES (?, ?)",
            (
                store.stem,
                json.dumps([workspace.root.as_uri()]),
            ),
        )

    def field(number, payload):
        tag = number * 8 + 2
        prefix = bytes([tag]) if tag < 128 else bytes([tag % 128 + 128, tag // 128])
        return prefix + bytes([len(payload)]) + payload

    human = field(19, field(2, b"Database prompt"))
    agent = field(20, field(1, b"Database answer"))
    args = field(1, b"CommandLine") + field(2, b"git status")
    call = field(4, field(2, b"run_command"))
    shell = field(5, call) + field(140, field(1, args))
    with sqlite3.connect(store) as db:
        db.execute("CREATE TABLE steps (idx, step_type, step_format, step_payload)")
        db.executemany(
            "INSERT INTO steps VALUES (?, ?, 0, ?)",
            [
                (0, 14, human),
                (1, 15, agent),
                (2, 132, shell),
            ],
        )
    done = workspace.run(SCRIPT, "outline", HOME=str(home), CODEX_HOME=str(home / ".codex"))
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[2:] == ["1 human: Database prompt", "2 agent: Database answer"]
