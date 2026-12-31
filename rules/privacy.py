import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kit import project
from kit.transcripts import SECRET

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
SAFE_EMAIL = re.compile(r"@(?:users\.noreply\.github\.com|(?:[\w-]+\.)*example\.\w+|\S+\.invalid)$")
SAFE_SENDERS = {"git@github.com", "noreply@github.com", "noreply@anthropic.com"}
HOME = re.compile(
    r"(?:/Users|/home)/(?!runner\b)[\w.-]+|[A-Za-z]:(?:\\{1,2}|/)Users(?:\\{1,2}|/)[\w.-]+"
)
PRIVATE = re.compile(
    r"(?:^|/)(?:\.env(?!\.example$)[\w.-]*|installed\.json|ledger\.jsonl|[^/]+\.pem)$"
)
RECORDS = ("docs/custom/", "docs/themes/", "docs/changes/")
SHAPES = {"_template.md", ".gitkeep"}
OBJECT_ID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")


def git(*args: str, check: bool = True) -> str:
    done = subprocess.run(["git", *args], cwd=project.root(), capture_output=True, check=check)
    return done.stdout.decode(errors="replace")


def problems(line: str) -> Iterator[str]:
    for match in EMAIL.finditer(line):
        if not SAFE_EMAIL.search(match[0]) and match[0] not in SAFE_SENDERS:
            yield "e-mail address"
    if HOME.search(line):
        yield "home folder path"
    if SECRET.search(line):
        yield "secret"


def private_file(name: str) -> bool:
    record = name.startswith(RECORDS) and name.rsplit("/", 1)[-1] not in SHAPES
    return record or PRIVATE.search(name) is not None


def in_files() -> Iterator[str]:
    names = git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    for name in filter(None, names):
        file = project.root() / name
        if private_file(name):
            yield f"{name}: private record or secret file: keep it out of git"
        if file.is_symlink() or not file.is_file():
            continue
        for number, line in enumerate(file.read_bytes().decode(errors="replace").splitlines(), 1):
            yield from (f"{name}:{number}: {problem}" for problem in problems(line))


def pushed_commits(lines: Iterator[str], remote_name: str) -> Iterator[str]:
    for line in lines:
        fields = line.split()
        if not fields:
            continue
        if len(fields) != 4 or not all(OBJECT_ID.fullmatch(fields[i]) for i in (1, 3)):
            raise SystemExit("privacy: invalid pre-push ref record")
        ref, local, _, remote = fields
        if not local.strip("0"):
            continue
        tip = git("rev-parse", "--verify", "--quiet", f"{local}^{{commit}}", check=False).strip()
        if not tip:
            raise SystemExit(f"privacy: cannot inspect commit history for {ref}")
        base = git("rev-parse", "--verify", "--quiet", f"{remote}^{{commit}}", check=False).strip()
        known = [base] if base else []
        yield from git("rev-list", tip, "--not", *known, f"--remotes={remote_name}").split()


def head_commits() -> list[str]:
    if not git("rev-parse", "--verify", "--quiet", "HEAD", check=False).strip():
        return []
    return git("rev-list", "HEAD", "--not", "--remotes").split()


def added_lines(commit: str) -> Iterator[tuple[str, str]]:
    name, hunk = "", False
    for line in git(
        "show", "--diff-merges=first-parent", "--format=", "--unified=0", commit
    ).splitlines():
        if line.startswith("diff --git "):
            name, hunk = "", False
        elif line.startswith("@@ "):
            hunk = True
        elif not hunk and line.startswith("+++ "):
            name = line[4:].removeprefix("b/")
        elif hunk and line.startswith("+"):
            yield name, line[1:]


def in_history(commits: Iterator[str] | None = None) -> Iterator[str]:
    for commit in dict.fromkeys(head_commits() if commits is None else commits):
        short = commit[:8]
        for email in set(git("show", "-s", "--format=%ae%n%ce", commit).split()):
            yield from (f"{short}: author or committer {p}" for p in problems(email))
        message = git("show", "-s", "--format=%B", commit).splitlines()
        yield from (f"{short}: message: {p}" for line in message for p in problems(line))
        names = git(
            "show",
            "--diff-merges=first-parent",
            "-z",
            "--name-only",
            "--diff-filter=ACMRT",
            "--format=",
            commit,
        ).split("\0")
        for name in filter(private_file, names):
            yield f"{short}: {name}: private record or secret file"
        for name, line in added_lines(commit):
            yield from (f"{short}: {name}: {p}" for p in problems(line))


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == "--pre-push":
        found = list(dict.fromkeys(in_history(pushed_commits(iter(sys.stdin), sys.argv[2]))))
    elif not sys.argv[1:]:
        found = list(dict.fromkeys([*in_files(), *in_history()]))
    else:
        raise SystemExit("usage: privacy.py [--pre-push REMOTE]")
    print("\n".join(found) or "privacy: clean")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
