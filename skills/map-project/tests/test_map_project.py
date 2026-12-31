import json
import subprocess
import sys

import pytest

SCRIPT = "skills/map-project/scripts/map_project.py"
VAULT = ".project-map/vault"
GOAL = "Keep the service entry point stable."
SOURCE = "service.py"
FAKE = """
import json
import os
import subprocess
import sys
from pathlib import Path

command, *args = sys.argv[1:]
with Path(os.environ["GRAPHIFY_LOG"]).open("a") as log:
    log.write(f"{command} {args!r}\\n")

if command == "clone":
    repo = Path(args[args.index("--out") + 1])
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "remote", "add", "origin", args[0]], check=True
    )
    (repo / "service.py").write_text("def main(): pass\\n")
elif command == "update":
    repo = Path(args[0])
    graph = repo / "graphify-out/graph.json"
    graph.parent.mkdir(exist_ok=True)
    source = os.environ.get("GRAPHIFY_SOURCE", "service.py")
    graph.write_text(json.dumps({"nodes": [
        {"id": "main", "label": "main()", "source_file": source, "source_location": "L1"},
        {"id": "ci", "label": "run", "source_file": ".github/ci.yml", "source_location": "L3"},
    ], "links": []}))
elif command == "export":
    assert args[0] == "obsidian"
    graph = Path(args[args.index("--graph") + 1])
    assert graph.exists()
    out = Path(args[args.index("--dir") + 1])
    revision = Path("service.py").read_text()
    if os.environ.get("GRAPHIFY_SOURCE"):
        source = json.loads(graph.read_text())["nodes"][0]["source_file"]
        revision += f"\\n- Member - {source}\\n"
    (out / "main().md").write_text("# main()\\n\\n" + revision)
    (out / os.environ.get("GRAPHIFY_NOTE", "helper.md")).write_text("# helper\\n")
    (out / "graph.canvas").write_text(json.dumps({
        "nodes": [{"type": "file", "file": "main().md"}], "edges": [],
    }))
elif command == "query":
    assert "--budget" in args and "--graph" in args
    graph = Path(args[args.index("--graph") + 1])
    source = json.loads(graph.read_text())["nodes"][0]["source_file"]
    print(f"NODE main() [src={source} loc=L1]")
    if os.environ.get("GRAPHIFY_LONG"):
        print("service " * 9000)
else:
    raise SystemExit(f"unexpected graphify command: {command}")
"""


@pytest.fixture
def mapped(workspace):
    workspace.write(SOURCE, "def main(): return 1\n")
    graphify = workspace.write("fake_bin/graphify", f"#!{sys.executable}\n{FAKE}")
    graphify.chmod(0o755)
    return workspace


def run(workspace, *args, **env):
    return workspace.run(
        SCRIPT, *args, GRAPHIFY_LOG=str(workspace.root / ".git/graphify.log"), **env
    )


def build(workspace, source="."):
    result = run(workspace, "build", source, "--goal", GOAL)
    assert result.returncode == 0, result.stderr
    return result


def test_rebuild_preserves_edited_code_knowledge_and_guide(mapped):
    mapped.write("Makefile", "test:\n\ttouch should-not-run\n")
    build(mapped)
    code = mapped.root / VAULT / "Code/main().md"
    code.write_text(code.read_text() + "\nHuman code comment.\n")
    code_before = code.read_bytes()
    goal = mapped.root / VAULT / "Knowledge/Project Goal.md"
    goal.write_text(goal.read_text() + "\nHuman goal comment.\n")
    goal_before = goal.read_bytes()
    guide = mapped.root / "docs/code-guide.md"
    guide.write_text(guide.read_text() + "\n## Agent judgment\n\nKeep main.\n")
    mapped.write(SOURCE, "def main(): return 2\n")
    result = build(mapped)
    assert code.read_bytes() == code_before and goal.read_bytes() == goal_before
    assert "Preserved a vault edit" in result.stderr
    assert "Keep main." in guide.read_text() and "Makefile:1" in guide.read_text()
    assert not (mapped.root / "should-not-run").exists()
    canvas = json.loads((code.parent / "graph.canvas").read_text())
    assert canvas["nodes"][0]["file"] == "Code/main().md"


def test_note_renamed_only_in_case_is_not_called_a_human_edit(mapped):
    build(mapped)
    done = run(mapped, "build", ".", "--goal", GOAL, GRAPHIFY_NOTE="Helper.md")
    assert done.returncode == 0 and "Preserved" not in done.stderr
    names = {path.name for path in (mapped.root / VAULT / "Code").iterdir()}
    assert "Helper.md" in names and "helper.md" not in names


def test_guide_lists_code_and_not_ci_steps_as_entry_points(mapped):
    build(mapped)
    guide = (mapped.root / "docs/code-guide.md").read_text()
    assert "`main()` at `service.py:1`" in guide
    assert ".github/ci.yml" not in guide


def test_memory_text_carries_no_path_of_this_computer(mapped):
    build(mapped, str(mapped.root))
    text = run(mapped, "memory").stdout.partition("# Project map")[2]
    assert ".project-map/vault" in text and str(mapped.root) not in text
    assert str(mapped.root) not in (mapped.root / "docs/code-guide.md").read_text()


def test_index_rejects_dead_links_and_missing_sources(mapped):
    build(mapped)
    mapped.write(
        f"{VAULT}/Knowledge/Decision.md",
        "---\ntype: decision\nupdated: 2026-05-19\n---\n\nUse [[Never created]].\n",
    )
    result = run(mapped, "index")
    assert result.returncode == 1
    assert "Decision.md: missing source" in result.stderr
    assert "dead or ambiguous link [[Never created]]" in result.stderr


def test_index_creates_and_recalls_a_linked_batch(mapped):
    build(mapped)
    source = mapped.write(
        ".project-map/notes.json",
        json.dumps(
            [
                {
                    "name": "Decision",
                    "type": "decision",
                    "source": "service.py:1",
                    "body": "Keep the [[Concept|service contract]] and "
                    "link [[Code/main()#main()]].",
                },
                {
                    "name": "Concept",
                    "type": "concept",
                    "source": "User goal",
                    "body": "The service contract links to [[Decision]].",
                },
            ]
        ),
    )
    indexed = run(mapped, "index", "--notes", source)
    assert indexed.returncode == 0, indexed.stderr
    assert "Indexed 3 knowledge notes" in indexed.stdout
    recall = run(mapped, "recall", "service contract decision")
    assert "Knowledge/Decision.md (decision, source: service.py:1)" in recall.stdout
    assert "NODE main() [src=service.py loc=L1]" in recall.stdout
    assert "Stale project map" not in recall.stdout
    pointer = run(mapped, "memory")
    assert "docs/memory/project-map.md" in pointer.stdout
    assert "Keep the service entry point stable." in pointer.stdout
    assert "recall" in pointer.stdout
    assert not (mapped.root / "docs/memory/project-map.md").exists()


def test_recall_reports_new_and_changed_code_and_bounds_output(mapped):
    build(mapped)
    result = run(mapped, "recall", "main")
    assert "Stale project map" not in result.stdout
    mapped.write(SOURCE, "def main(): return 2\n")
    mapped.write("new_module.py", "def helper(): pass\n")
    result = run(mapped, "recall", "main", GRAPHIFY_LONG="yes")
    assert result.returncode == 0, result.stderr
    assert "Stale project map" in result.stdout
    assert result.stdout.rstrip().endswith("[truncated]")
    assert len(result.stdout) <= 3601


def test_missing_graphify_stops_before_building(workspace):
    result = run(workspace, "build", ".", "--goal", GOAL, PATH=str(workspace.bin))
    assert result.returncode == 1
    assert "Put graphify on PATH" in result.stderr
    assert not (workspace.root / ".project-map").exists()


def test_maps_matching_checkout_in_place_and_ignores_default_vault(mapped):
    subprocess.run(
        ["git", "remote", "add", "origin", "git@github.com:Team/Product.git"],
        cwd=mapped.root,
        check=True,
    )
    build(mapped, "https://github.com/team/product")
    logged = (mapped.root / ".git/graphify.log").read_text()
    assert "clone " not in logged and f"update ['{mapped.root.resolve()}']" in logged
    assert (mapped.root / "graphify-out/graph.json").is_file()
    checked = subprocess.run(
        ["git", "check-ignore", "--", f"{VAULT}/Knowledge/Project Goal.md"],
        cwd=mapped.root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert checked.returncode == 0
    assert checked.stdout.strip() == f"{VAULT}/Knowledge/Project Goal.md"


def test_nonmatching_url_clones_into_project_data(mapped):
    build(mapped, "https://github.com/team/product.git")
    clone = mapped.root / ".project-map/repos/team/product"
    assert (clone / "graphify-out/graph.json").is_file()
    commands = (mapped.root / ".git/graphify.log").read_text().splitlines()
    assert commands[0].startswith("clone ") and "--out" in commands[0]
    assert "service.py:1" in (mapped.root / "docs/code-guide.md").read_text()


def test_named_vault_keeps_existing_notes_and_obsidian_settings(mapped):
    settings = mapped.root / "project.toml"
    settings.write_text(
        settings.read_text().replace('vault = ".project-map/vault"', 'vault = "Mine"')
    )
    mine = mapped.write("Mine/Code/main().md", "Human note with a colliding name\n")
    config = mapped.write("Mine/.obsidian/graph.json", '{"filter": "personal"}\n')
    build(mapped)
    assert mine.read_text() == "Human note with a colliding name\n"
    assert json.loads(config.read_text()) == {"filter": "personal"}
    assert (mapped.root / "Mine/Knowledge/Project Goal.md").is_file()


@pytest.mark.parametrize("kind", ["note", "canvas"])
def test_staged_export_refuses_symlink(mapped, kind):
    fake = mapped.bin / "graphify"
    text = fake.read_text().replace(
        'elif command == "query":',
        """    name = 'linked.md' if os.environ['SYMLINK_KIND'] == 'note' else 'graph.canvas'
    linked = out / name
    if linked.exists():
        linked.unlink()
    target = out / ('main().md' if os.environ['SYMLINK_KIND'] == 'note' else 'regular.json')
    if not target.exists():
        target.write_text('{"nodes":[]}')
    linked.symlink_to(target)
elif command == "query":""",
    )
    fake.write_text(text)
    result = run(mapped, "build", ".", "--goal", GOAL, SYMLINK_KIND=kind)
    assert result.returncode == 1 and "symlink" in result.stderr
    assert not (mapped.root / VAULT / "Code/linked.md").exists()


@pytest.mark.parametrize("kind", ["directory", "file"])
def test_graph_refresh_refuses_symlink_created_by_update(mapped, kind):
    fake = mapped.bin / "graphify"
    fake.write_text(
        fake.read_text().replace(
            'elif command == "export":',
            """    linked = graph.parent if os.environ['SYMLINK_KIND'] == 'directory' else graph
    moved = linked.with_name('actual-' + linked.name)
    linked.rename(moved)
    linked.symlink_to(moved)
elif command == "export":""",
        )
    )
    result = run(mapped, "build", ".", "--goal", GOAL, SYMLINK_KIND=kind)
    assert result.returncode == 1 and "symlink" in result.stderr
    assert "export " not in (mapped.root / ".git/graphify.log").read_text()


def test_publish_rejects_broken_directory_symlink_before_mkdir(mapped):
    code = mapped.root / VAULT / "Code"
    code.parent.mkdir(parents=True)
    missing = mapped.root / "missing-directory"
    code.symlink_to(missing, target_is_directory=True)
    result = run(mapped, "build", ".", "--goal", GOAL)
    assert result.returncode == 1 and "Refusing a symlink" in result.stderr
    assert code.is_symlink() and not missing.exists()


def test_export_and_recall_escape_unusual_paths(mapped):
    name = "odd`\n# heading.py"
    mapped.write(name, "def helper(): pass\n")
    result = run(mapped, "build", ".", "--goal", GOAL, GRAPHIFY_SOURCE=name)
    assert result.returncode == 0, result.stderr
    note = (mapped.root / VAULT / "Code/main().md").read_text()
    escaped = r"odd\u0060\n# heading.py"
    assert f"Member - {escaped}" in note and "\n# heading.py" not in note
    found = run(mapped, "recall", "main").stdout
    assert f"[src={escaped} loc=L1]" in found
    original = json.loads((mapped.root / "graphify-out/graph.json").read_text())
    assert original["nodes"][0]["source_file"] == name
