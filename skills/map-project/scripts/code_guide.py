import re
from collections import Counter
from pathlib import Path

from code_graph import atomic_write, display_path, load_json

from kit import merge

GUIDE = Path("docs/code-guide.md")
MANIFESTS = {
    "Cargo.toml",
    "CMakeLists.txt",
    "Dockerfile",
    "Gemfile",
    "Justfile",
    "Makefile",
    "Package.swift",
    "Pipfile",
    "WORKSPACE",
    "build.gradle",
    "build.gradle.kts",
    "composer.json",
    "deno.json",
    "go.mod",
    "justfile",
    "meson.build",
    "package.json",
    "pom.xml",
    "pyproject.toml",
    "requirements.txt",
    "setup.cfg",
    "setup.py",
    "tox.ini",
}
SCRIPTS = re.compile(
    r"\b(?:build|compile|dev|install|lint|main|pytest|run|scripts|start|test|"
    r"entry_points|entrypoint|entry-points|executor|depends_on)\b|^\s*(?:CMD|ENTRYPOINT|RUN)\s",
    re.IGNORECASE,
)
ENTRY = re.compile(
    r"^(?:__main__|main|cli|run|start|serve)(?:\(\))?$|\b(?:main|__main__)\.[\w+]+$",
    re.IGNORECASE,
)
NOT_CODE = {".cfg", ".ini", ".json", ".md", ".rst", ".toml", ".txt", ".yaml", ".yml"}
LINE = re.compile(r"L?(\d+)")


def inline(text: str) -> str:
    value = " ".join(text.split())[:220]
    delimiter = "`" * (1 + max((len(run) for run in re.findall(r"`+", value)), default=0))
    return f"{delimiter} {value} {delimiter}" if "`" in value else f"`{value}`"


def location(data: dict) -> str:
    path = display_path(data.get("source_file") or "")
    line = LINE.match(str(data.get("source_location", "")))
    return inline(f"{path}:{line[1]}" if line else path) if path else ""


def section(title: str, rows: list[str], empty: str) -> str:
    content = "\n".join(f"- {row}" for row in rows) or empty
    return f"## {title}\n\n{content}"


def build_inputs(repo: Path, paths: list[Path]) -> list[str]:
    evidence = []
    for name in sorted(paths, key=lambda path: path.parts[0] == ".github"):
        workflow = name.parts[:2] == (".github", "workflows")
        if not workflow and name.name not in MANIFESTS:
            continue
        with (repo / name).open(encoding="utf-8", errors="replace") as file:
            matches = []
            for line_no, line in enumerate(file, start=1):
                if SCRIPTS.search(line) and not line.lstrip().startswith("#"):
                    matches.append(f"{inline(f'{name}:{line_no}')} {inline(line.strip())}")
                    if len(matches) == 6:
                        break
        evidence.extend(matches or [f"{inline(f'{name}:1')} (manifest)"])
        if len(evidence) >= 24:
            break
    return evidence[:24]


def is_code(node: dict) -> bool:
    file = node.get("source_file")
    return bool(file) and Path(file).suffix not in NOT_CODE


def graph_facts(graph: dict) -> tuple[list[str], list[str]]:
    nodes = {node["id"]: node for node in graph.get("nodes", [])}
    links = graph.get("links", graph.get("edges", []))
    degrees: Counter = Counter()
    deps: list[str] = []
    seen: set[tuple[str, str]] = set()
    for edge in links:
        origin, destination = edge["source"], edge["target"]
        degrees.update((origin, destination))
        origin_file = nodes.get(origin, {}).get("source_file")
        destination_file = nodes.get(destination, {}).get("source_file")
        if (
            len(deps) < 8
            and origin_file
            and destination_file
            and origin_file != destination_file
            and str(edge.get("relation", "")).startswith("import")
            and (origin_file, destination_file) not in seen
        ):
            cite = location(edge) or location(nodes[origin])
            deps.append(
                f"{inline(display_path(origin_file))} imports "
                f"{inline(display_path(destination_file))} ({cite})"
            )
            seen.add((origin_file, destination_file))
    code = [node for node in nodes.values() if is_code(node)]
    ordered = sorted(code, key=lambda node: (-degrees[node["id"]], str(node["id"])))
    entries = [
        f"{inline(str(node.get('label', node['id'])))} at {location(node)}"
        for node in ordered
        if location(node) and ENTRY.search(str(node.get("label", node["id"])))
    ][:8]
    hubs = [
        f"{inline(str(node.get('label', node['id'])))} at {location(node)} "
        f"({degrees[node['id']]} connections)"
        for node in ordered
        if location(node)
    ][:8]
    return entries, hubs + deps


def write(target: Path, repo: Path, graph: Path, source: str, files: list[Path], goal: str) -> Path:
    path = target / GUIDE
    if path.resolve() != path:
        raise SystemExit(f"Refusing a symlink in the code guide path: {path}")
    current = path.read_text(encoding="utf-8") if path.exists() else "# Code guide\n"
    entries, modules = graph_facts(load_json(graph))
    display_repo = repo.relative_to(target).as_posix() if repo.is_relative_to(target) else str(repo)
    origin = "this repository" if Path(source).expanduser().is_dir() else inline(source)
    body = [
        f"Source: {origin}. Paths below are relative to {inline(display_repo)}.",
        section("Goal", [inline(goal)], ""),
        section("Entry points", entries, "Graphify found no conventional entry point."),
        section("Modules and dependencies", modules, "Graphify found no code nodes."),
        section(
            "Build, run and test", build_inputs(repo, files), "No build or CI manifests were found."
        ),
    ]
    updated = merge.with_block(str(GUIDE), current, "\n\n".join(body))
    if updated != current:
        atomic_write(path, updated.encode())
    return path
