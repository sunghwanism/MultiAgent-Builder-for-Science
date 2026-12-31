import json
import os
import re
import shlex
import subprocess
import sys
import tomllib
from hashlib import sha256
from importlib import import_module
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kit import project, report
from kit.clis.source import policy
from rules.checks import Finding, check_python
from rules.hook import call, feedback, matches, policy_decision

HUNK = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@")
FIX = "Fix these if you changed them in this turn:"
TELL = "Tell the human about these and do not edit them:"
STOP_END = (
    "Then give your complete previous answer again with the points added. "
    "The human may see only the last message."
)


def git(base: Path, *args: str) -> list[str]:
    done = subprocess.run(["git", *args], cwd=base, capture_output=True, text=True)
    return done.stdout.splitlines()


def changed_lines(base: Path, name: str) -> set[int] | None:
    if not git(base, "ls-files", "--", name) or not git(base, "rev-parse", "--verify", "HEAD"):
        return None
    lines: set[int] = set()
    for line in git(base, "diff", "--unified=0", "--no-ext-diff", "HEAD", "--", name):
        if match := HUNK.match(line):
            first, count = int(match[1]), int(match[2] or 1)
            lines.update(range(first, first + count))
    return lines


def check_skill(source: str, budget: int) -> list[Finding]:
    lines = source.splitlines()
    found: list[Finding] = []
    if len(lines) > budget:
        found.append((budget, f"{len(lines)} lines, budget is {budget}: cut or move into scripts"))
    if not re.match(r"---\nname: [a-z-]+\ndescription: .+\n---\n", source):
        found.append((1, "frontmatter needs name and a one-line description"))
    return found + [
        (number, "unfinished placeholder")
        for number, line in enumerate(lines, start=1)
        if re.search(r"\b(TODO|TBD|FIXME)\b", line)
    ]


def file_findings(
    only: str | None, base: Path | None = None, names: set[str] | None = None
) -> list[tuple[str, str]]:
    base = base or project.root()
    config = tomllib.loads((project.root() / "project.toml").read_text())
    ignored = tuple(f"{folder}/" for folder in config["rules"]["ignore"])
    scope = names
    if names is None:
        names = set(project.files(base))
    own = base == project.root()
    results: list[tuple[str, str]] = []
    for name in sorted(names):
        file = base / name
        if only not in (None, name) or name.startswith(ignored):
            continue
        if not file.is_file() or file.resolve() != file:
            continue
        found: list[Finding] = []
        if file.suffix == ".py":
            found = check_python(name, file.read_text(), config, own)
        elif file.name == "SKILL.md" and own:
            found = check_skill(file.read_text(), config["rules"]["max_skill_lines"])
        if found and not own and (touched := changed_lines(base, name)) is not None:
            found = [item for item in found if item[0] in touched]
        results += [(name, f"{name}:{line}: {message}") for line, message in sorted(found)]
    frozen = git(base, "diff", "--name-only", "--diff-filter=MD", "HEAD", "--", "*_frozen.py")
    return results + [
        (name, f"{name}:1: frozen file changed: add a new module instead")
        for name in frozen
        if only in (None, name) and (scope is None or name in scope)
    ]


def findings(only: str | None, base: Path | None = None) -> list[str]:
    return [message for _, message in file_findings(only, base)]


def hook(guard: bool) -> int:
    operation = call(json.load(sys.stdin))
    root, target = project.root(), project.target()
    if guard:
        prefix = str(root.relative_to(target)) if root.is_relative_to(target) else ""
        results, ask = policy_decision(operation, target, policy(prefix))
    else:
        results, ask = [], False
        for edited in operation.paths:
            home = next((home for home in (root, target) if edited.is_relative_to(home)), None)
            if home is not None:
                results.extend(findings(edited.relative_to(home).as_posix(), home))
    if operation.cli == "claude":
        if results:
            print("\n".join(results), file=sys.stderr)
        return 2 if results else 0
    print(json.dumps(feedback(operation, results, guard, ask)))
    return 0


def git_paths(base: Path, *args: str) -> set[str]:
    done = subprocess.run(["git", args[0], "-z", *args[1:]], cwd=base, capture_output=True)
    if done.returncode:
        return set()
    return {os.fsdecode(path) for path in done.stdout.split(b"\0") if path}


def changed_paths(base: Path, head: str) -> set[str]:
    diff = (
        ("diff", "--name-only", "--no-renames", "--no-ext-diff", "HEAD")
        if head
        else ("ls-files", "--cached")
    )
    return git_paths(base, *diff) | git_paths(base, "ls-files", "--others", "--exclude-standard")


def hypothesis_findings(root: Path, target: Path, ask: list[str]) -> list[tuple[bool, str]]:
    skill = Path("skills/hypothesis-log")
    homes = (root,) if root == target else (target / ".agents", target / ".claude")
    if not any((home / skill / "SKILL.md").is_file() for home in homes):
        return []
    folder = project.path("hypotheses")
    index = folder / "INDEX.md"
    if not index.exists() and not any(folder.glob("H*-*.md")):
        return []
    ledger = import_module("skills.hypothesis-log.scripts.ledger")
    issues = []
    command = shlex.quote(str(root / "skills/hypothesis-log/scripts/hypothesis.py"))
    for file in sorted(folder.glob("H*-*.md")):
        try:
            note = ledger.read(file)
        except (OSError, ValueError, KeyError, IndexError, SystemExit):
            continue
        if ledger.display_status(note) == "supported, not reviewed":
            key = shlex.quote(note["id"])
            issues.append(
                (
                    False,
                    f"{key}: supported, not reviewed. Have the reviewer record it "
                    f"with python {command} review {key} --by <who> --text <finding>.",
                )
            )
    index_path = index.relative_to(target).as_posix()
    index_protected = matches(index_path, ask)
    try:
        if index.is_file() and index.read_bytes() == ledger.render_index().encode():
            return issues
    except (OSError, ValueError, KeyError, IndexError, SystemExit) as error:
        return [
            *issues,
            (index_protected, f"{index_path}: could not verify the generated index ({error})"),
        ]
    return [*issues, (index_protected, f"{index_path}: differs from the generated index.")]


def turn_findings(heads: dict[str, str]) -> list[tuple[bool, str]]:
    root, target = project.root(), project.target()
    prefix = root.relative_to(target).as_posix() if root.is_relative_to(target) else "."
    permissions = policy(prefix)
    ask, deny = (
        [item.removeprefix("./") for item in permissions[key]] for key in ("ask_edit", "deny_edit")
    )
    index = project.path("hypotheses") / "INDEX.md"
    results = hypothesis_findings(root, target, ask)
    results += [
        (
            matches(file.relative_to(target).as_posix(), ask),
            f"{file.relative_to(target)}: report digest missing or mismatched.",
        )
        for file in sorted(project.path("reports").glob("H*/*.json"))
        if report.verified(file) is None
    ]
    for base in dict.fromkeys((root, target)):
        if not (base / ".git").exists():
            continue
        key = str(base)
        head = next(iter(git(base, "rev-parse", "--verify", "HEAD")), "")
        previous = heads.get(key)
        heads[key] = head
        names = changed_paths(base, head)
        committed = (
            git_paths(base, "diff", "--name-only", "--no-renames", "--no-ext-diff", previous, head)
            if previous and head and previous != head
            else set()
        )
        if base == target and root != target and prefix != ".":
            names = {name for name in names if not name.startswith(prefix + "/")}
            committed = {name for name in committed if not name.startswith(prefix + "/")}
        for name in sorted(names | committed):
            path = base / name
            display = path.relative_to(target).as_posix() if path.is_relative_to(target) else name
            protected = matches(display, ask)
            if protected or (
                name in names and path != index and matches(display, deny) and not path.exists()
            ):
                state = sha256(path.read_bytes()).hexdigest()[:12] if path.is_file() else "deleted"
                results.append((True, f"{display!r}: changed, needs approval ({state})"))
        for name, message in file_findings(None, base, names) if names else []:
            path = base / name
            display = path.relative_to(target).as_posix() if path.is_relative_to(target) else name
            results.append((matches(display, ask), message))
    return results


def unreported() -> list[tuple[bool, str]]:
    file = project.path("changes") / "reported.json"
    saved = json.loads(file.read_text()) if file.is_file() else []
    before = saved if isinstance(saved, list) else saved["findings"]
    heads = {} if isinstance(saved, list) else saved["heads"].copy()
    results = turn_findings(heads)
    state = {"findings": [line for _, line in results], "heads": heads}
    if state != saved:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(state))
    return [(protected, line) for protected, line in results if line not in before]


def stop(cli: str) -> int:
    payload = json.load(sys.stdin)
    if payload.get("stop_hook_active") or payload.get("continuationActive"):
        return 0
    results = unreported()
    if results:
        decision = "continue" if cli == "agy" else "block"
        fixes = [line for protected, line in results if not protected]
        notices = [line for protected, line in results if protected]
        sections = ([FIX, *fixes] if fixes else []) + ([TELL, *notices] if notices else [])
        print(json.dumps({"decision": decision, "reason": "\n".join([*sections, STOP_END])}))
    return 0


def main() -> int:
    if sys.argv[1:] in (["--hook"], ["--guard"]):
        return hook(sys.argv[1] == "--guard")
    if len(sys.argv) == 2 and sys.argv[1] in ("--stop-claude", "--stop-codex", "--stop-agy"):
        return stop(sys.argv[1].removeprefix("--stop-"))
    results = findings(None)
    if project.target() != project.root() and project.installed().is_file():
        results += findings(None, project.target())
    print("\n".join(results) or "rules: clean")
    return 1 if results else 0


if __name__ == "__main__":
    raise SystemExit(main())
