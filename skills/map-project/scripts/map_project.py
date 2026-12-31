import argparse
import fcntl
import shlex
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import code_graph
import code_guide
import knowledge
from code_graph import CODE_DIR, GRAPH_PATH, Graphify, load_json, write_json

from kit import project

MAX_RECALL = 3600
QUERY_BUDGET = "320"


@dataclass(frozen=True)
class Layout:
    target: Path
    data: Path
    vault: Path
    memory: Path

    @classmethod
    def load(cls) -> "Layout":
        target = project.target()
        data = target / ".project-map"
        if data.resolve() != data:
            raise SystemExit(f"Refusing a symlink as the project map data directory: {data}")
        vault = Path(project.setting("map.vault")).expanduser()
        memory = Path(project.setting("map.memory")).expanduser()
        return cls(target, data, (target / vault).resolve(), target / memory)

    @property
    def state(self) -> Path:
        return self.data / "state.json"

    @property
    def notes(self) -> Path:
        return self.data / "knowledge-index.json"

    def exclusions(self, repo: Path) -> tuple[Path, ...]:
        return (
            *([self.data] if not repo.is_relative_to(self.data) else []),
            *([self.vault] if not repo.is_relative_to(self.vault) else []),
            (repo / GRAPH_PATH).parent,
            self.target / code_guide.GUIDE,
            self.memory,
        )

    def previous(self) -> dict:
        if not self.state.is_file():
            raise SystemExit(
                "No project map found. Run map-project build SOURCE --goal GOAL first."
            )
        state = load_json(self.state)
        if state["vault"] != str(self.vault):
            raise SystemExit("The vault setting changed. Rebuild the project map before using it.")
        return state


def build(args: argparse.Namespace, layout: Layout, graphify: Graphify) -> None:
    goal = args.goal.strip()
    if not goal:
        raise SystemExit("--goal cannot be empty")
    state = load_json(layout.state) if layout.state.is_file() else {}
    ignore = layout.data / ".gitignore"
    try:
        with ignore.open("x", encoding="utf-8") as file:
            file.write("*\n")
    except FileExistsError:
        pass
    repo = code_graph.repository(args.source, layout.target, layout.data, graphify)
    exclusions = layout.exclusions(repo)
    signature, files = code_graph.snapshot(repo, exclusions)
    graph = code_graph.refresh(repo, graphify)
    with TemporaryDirectory(prefix="obsidian-", dir=layout.data) as stage:
        with code_graph.display_graph(graph) as display:
            graphify.run(repo, "export", "obsidian", "--graph", str(display), "--dir", stage)
        generated = code_graph.export_files(Path(stage))
    if not any(name.endswith(".md") for name in generated):
        raise SystemExit("Graphify exported no code notes")
    if signature != code_graph.snapshot(repo, exclusions)[0]:
        raise SystemExit("Repository files changed during the build. Run map-project build again.")
    vault_key = code_graph.digest(str(layout.vault).encode())[:24]
    changed = code_graph.publish(
        generated, layout.vault / CODE_DIR, layout.data / f"code-{vault_key}.json"
    )
    for path in changed:
        print(f"Preserved a vault edit: {path}", file=sys.stderr)
    goal_note = knowledge.ensure_goal(layout.vault, goal, state, "graph.canvas" in generated)
    guide = code_guide.write(layout.target, repo, graph, args.source, files, goal)
    write_json(
        layout.state,
        {
            "repo": str(repo),
            "source": args.source,
            "goal": goal,
            "goal_note": goal_note,
            "vault": str(layout.vault),
            "built": datetime.now(UTC).isoformat(timespec="seconds"),
            "signature": signature,
            "graph_modified": graph.stat().st_mtime_ns,
        },
    )
    count = knowledge.index(layout.vault, layout.notes)
    code_count = sum(name.endswith(".md") for name in generated)
    print(f"Vault: {layout.vault} ({code_count} code notes, {count} knowledge notes)")
    print(f"Code guide: {guide}")


def stale(layout: Layout, state: dict, repo: Path, graph: Path) -> bool:
    if not graph.is_file() or state["graph_modified"] != graph.stat().st_mtime_ns:
        return True
    return state["signature"] != code_graph.snapshot(repo, layout.exclusions(repo))[0]


def recall(args: argparse.Namespace, layout: Layout, graphify: Graphify) -> None:
    state = layout.previous()
    repo = Path(state["repo"])
    graph = repo / GRAPH_PATH
    lines = []
    if stale(layout, state, repo, graph):
        lines.append("Stale project map. Repository files or graph changed since the build.")
    lines.extend(
        [
            "Knowledge notes (paths relative to the vault):",
            *(
                knowledge.recall(layout.notes, args.question)
                or ["No indexed knowledge notes matched."]
            ),
        ]
    )
    lines.append(f"Graphify code locations relative to {repo}:")
    if graph.is_file():
        with code_graph.display_graph(graph) as display:
            answer = graphify.run(
                repo,
                "query",
                args.question,
                "--graph",
                str(display),
                "--budget",
                QUERY_BUDGET,
                "--depth",
                "2",
                allowed=(0, 3, 4),
            )
        lines.extend(
            "[Graphify omitted additional matches]" if line.startswith("[!] TRUNCATED:") else line
            for line in (answer or "No graph nodes matched.").splitlines()
        )
    else:
        lines.append("Graph file missing. Rebuild the project map.")
    answer = "\n".join(lines)
    truncated = "\n[truncated]"
    if len(answer) > MAX_RECALL:
        answer = answer[: MAX_RECALL - len(truncated)].rstrip() + truncated
    print(answer)


def memory(layout: Layout) -> None:
    state = layout.previous()
    relative = project.root().is_relative_to(layout.target)
    builder = project.root().relative_to(layout.target) if relative else project.root()
    script = builder / "skills/map-project/scripts/map_project.py"
    command = shlex.join(["uv", "run", "--project", str(builder), "python", str(script), "recall"])
    goal = " ".join(state["goal"].split())
    if len(goal) > 260:
        goal = goal[:257] + "..."
    inside = layout.vault.is_relative_to(layout.target)
    vault = layout.vault.relative_to(layout.target) if inside else layout.vault
    source = "this repository" if Path(state["source"]).is_dir() else state["source"]
    print(f"""Proposed destination: {layout.memory}

# Project map

- Covers {source} and the goal {goal}
- Obsidian vault: `{vault}`
- Built: {state["built"]}
- From the project root, recall with `{command} "QUESTION"`.""")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build and recall a project map in Obsidian")
    commands = parser.add_subparsers(dest="command", required=True)
    build_args = commands.add_parser("build")
    build_args.add_argument("source", help="GitHub repository URL or local folder")
    build_args.add_argument("--goal", required=True)
    index_args = commands.add_parser("index")
    index_args.add_argument("--notes", type=Path, help="add a JSON array of new knowledge notes")
    commands.add_parser("recall").add_argument("question")
    commands.add_parser("memory")
    args = parser.parse_args()
    graphify = Graphify() if args.command in {"build", "recall"} else None
    layout = Layout.load()
    if args.command == "build":
        layout.data.mkdir(parents=True, exist_ok=True)
    elif not layout.state.is_file():
        layout.previous()
    with (layout.data / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.command == "build":
            build(args, layout, graphify)
        elif args.command == "recall":
            recall(args, layout, graphify)
        elif args.command == "index":
            layout.previous()
            count = knowledge.index(layout.vault, layout.notes, args.notes)
            print(f"Indexed {count} knowledge notes.")
        else:
            memory(layout)


if __name__ == "__main__":
    main()
