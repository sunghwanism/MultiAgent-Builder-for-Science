import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
from contextlib import contextmanager, suppress
from pathlib import Path
from tempfile import NamedTemporaryFile

GRAPH_PATH = Path("graphify-out/graph.json")
CODE_DIR = "Code"
GITHUB = re.compile(
    r"(?:https?://(?:www\.)?github\.com/|ssh://git@github\.com/|git@github\.com:)"
    r"([a-z0-9][a-z0-9-]*)/([a-z0-9_.-]+?)(?:\.git)?/?",
    re.IGNORECASE,
)
WIKILINK = re.compile(r"(?<!\\)\[\[([^\[\]\r\n]+)\]\]")
GIT_SETTINGS = {
    "core.hooksPath": os.devnull,
    "core.fsmonitor": "false",
    "pull.ff": "only",
    "submodule.recurse": "false",
}
IGNORED = {".git", ".venv", ".project-map", "node_modules", "graphify-out"}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def atomic_write(path: Path, data: bytes, *, replace: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(data)
            file.close()
            if replace:
                temp.replace(path)
            else:
                os.link(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def write_json(path: Path, data) -> None:
    atomic_write(path, (json.dumps(data, ensure_ascii=True) + "\n").encode())


def display_path(path: str) -> str:
    if re.search(r"[`\\\x00-\x1f\x7f]", path):
        return json.dumps(path, ensure_ascii=True)[1:-1].replace("`", r"\u0060")
    return path


@contextmanager
def display_graph(graph: Path):
    data = load_json(graph)
    changed = False
    for node in data["nodes"]:
        source = node.get("source_file") or ""
        if (escaped := display_path(source)) != source:
            node["source_file"] = escaped
            changed = True
    if changed:
        with NamedTemporaryFile(suffix=".json") as file:
            Path(file.name).write_text(json.dumps(data))
            yield Path(file.name)
    else:
        yield graph


def git_env() -> dict[str, str]:
    env = os.environ.copy()
    start = int(env.get("GIT_CONFIG_COUNT", "0"))
    for index, (key, value) in enumerate(GIT_SETTINGS.items(), start):
        env[f"GIT_CONFIG_KEY_{index}"] = key
        env[f"GIT_CONFIG_VALUE_{index}"] = value
    env["GIT_CONFIG_COUNT"] = str(start + len(GIT_SETTINGS))
    return env


def git(cwd: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", *args], cwd=cwd, env=git_env(), capture_output=True, check=False)


class Graphify:
    def __init__(self) -> None:
        executable = shutil.which("graphify")
        if executable is None:
            raise SystemExit("Graphify is required for project mapping. Put graphify on PATH.")
        self.executable = executable

    def run(self, repo: Path, *args: str, allowed: tuple[int, ...] = (0,)) -> str:
        result = subprocess.run(
            [self.executable, *args],
            cwd=repo,
            env=git_env(),
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
        if result.returncode not in allowed or "warning: git pull failed:" in result.stderr:
            detail = (result.stderr or result.stdout).strip()
            raise SystemExit(f"graphify {args[0]} failed ({result.returncode}): {detail[:2000]}")
        return result.stdout.strip()


def github_repo(value: str) -> tuple[str, str] | None:
    match = GITHUB.fullmatch(value)
    if match and match[2] not in {".", ".."}:
        return match[1].lower(), match[2].lower()
    return None


def same_remote(repo: Path, identity: tuple[str, str]) -> bool:
    result = git(repo, "config", "--local", "--get-regexp", r"^remote\..*\.url$")
    urls = (line.partition(" ")[2] for line in os.fsdecode(result.stdout).splitlines())
    return any(github_repo(url) == identity for url in urls)


def repository(source: str, target: Path, data: Path, graphify: Graphify) -> Path:
    identity = github_repo(source)
    if identity is None:
        repo = Path(source).expanduser().resolve()
        if not repo.is_dir():
            raise SystemExit("SOURCE must be a GitHub repository URL or an existing local folder")
        return repo
    if (target / ".git").exists() and same_remote(target, identity):
        return target
    out = data / "repos" / identity[0] / identity[1]
    if out.resolve() != out:
        raise SystemExit(f"Refusing a symlink in the clone destination: {out}")
    if out.exists() and (not (out / ".git").exists() or not same_remote(out, identity)):
        raise SystemExit(f"Clone destination contains a different repository: {out}")
    graphify.run(target, "clone", source, "--out", str(out))
    if not (out / ".git").exists():
        raise SystemExit(f"Graphify did not create a checkout at {out}")
    return out


def visible_files(repo: Path):
    if (repo / ".git").exists():
        result = git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
        result.check_returncode()
        yield from (Path(os.fsdecode(name)) for name in result.stdout.split(b"\0") if name)
        return
    for directory, folders, files in os.walk(repo):
        folders[:] = sorted(set(folders) - IGNORED)
        yield from ((Path(directory) / name).relative_to(repo) for name in files)


def snapshot(repo: Path, excluded: tuple[Path, ...]) -> tuple[str, list[Path]]:
    sha = hashlib.sha256()
    files: list[Path] = []
    for name in sorted(set(visible_files(repo))):
        path = repo / name
        if any(path.is_relative_to(skip) for skip in excluded):
            continue
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode) or path.resolve() != path:
            continue
        sha.update(os.fsencode(name))
        sha.update(f"\0{info.st_size}:{info.st_mtime_ns}:{info.st_ctime_ns}\0".encode())
        files.append(name)
    return sha.hexdigest(), files


def refuse_output_symlinks(folder: Path) -> None:
    if folder.is_symlink():
        raise SystemExit(f"Refusing a symlink in generated output: {folder}")
    for file in folder.rglob("*"):
        if file.is_symlink():
            raise SystemExit(f"Refusing a symlink in generated output: {file}")


def refresh(repo: Path, graphify: Graphify) -> Path:
    graph = repo / GRAPH_PATH
    refuse_output_symlinks(graph.parent)
    graphify.run(repo, "update", str(repo))
    refuse_output_symlinks(graph.parent)
    if not graph.is_file():
        raise SystemExit(f"Graphify did not produce {graph}")
    return graph


def rewrite_link(match: re.Match[str], stems: set[str]) -> str:
    target = re.split(r"[#|]", match[1], maxsplit=1)[0]
    return "[[" + CODE_DIR + "/" + match[1] + "]]" if target in stems else match[0]


def export_files(staging: Path) -> dict[str, bytes]:
    refuse_output_symlinks(staging)
    notes = sorted(staging.glob("*.md"))
    stems = {note.stem for note in notes}
    generated = {
        file.name: WIKILINK.sub(
            lambda match: rewrite_link(match, stems), file.read_text(encoding="utf-8")
        ).encode()
        for file in notes
    }
    for canvas in sorted(staging.glob("*.canvas")):
        content = load_json(canvas)
        for node in content["nodes"]:
            if node.get("type") == "file" and node["file"] in generated:
                node["file"] = f"{CODE_DIR}/{node['file']}"
        generated[canvas.name] = (json.dumps(content, ensure_ascii=False) + "\n").encode()
    return generated


def regular_bytes(path: Path) -> bytes | None:
    if not path.is_symlink() and path.is_file():
        return path.read_bytes()
    return None


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def owned_files(manifest: Path, folder: Path) -> dict[str, str]:
    if not manifest.is_file():
        return {}
    saved = load_json(manifest)
    owned = saved["owned"]
    for name, proposed in saved.get("pending", {}).items():
        if Path(name).name != name:
            continue
        content = regular_bytes(folder / name)
        if content is not None and proposed == digest(content):
            owned[name] = proposed
    return {name: value for name, value in owned.items() if Path(name).name == name}


def absent(path: Path) -> bool:
    return not (path.exists() or path.is_symlink())


def install_export(destination: Path, content: bytes, previous: str | None) -> bool:
    current = regular_bytes(destination)
    if current is None and absent(destination):
        try:
            atomic_write(destination, content, replace=False)
        except FileExistsError:
            return False
    elif current is not None and previous == digest(current):
        if current != content:
            atomic_write(destination, content)
    else:
        return False
    return True


def remove_stale(folder: Path, previous: dict[str, str], generated: dict[str, bytes]) -> list[Path]:
    edited: list[Path] = []
    for name in previous.keys() - generated.keys():
        path = folder / name
        current = regular_bytes(path)
        if current is not None and previous[name] == digest(current):
            with suppress(FileNotFoundError):
                path.unlink()
        elif not absent(path):
            edited.append(path)
    return edited


def publish(generated: dict[str, bytes], folder: Path, manifest: Path) -> list[Path]:
    if any(path.is_symlink() for path in (folder, *folder.parents)):
        raise SystemExit(f"Refusing a symlink in the generated code directory path: {folder}")
    folder.mkdir(parents=True, exist_ok=True)
    previous = owned_files(manifest, folder)
    preserved = remove_stale(folder, previous, generated)
    pending = {}
    for name, content in generated.items():
        path = folder / name
        current = regular_bytes(path)
        if absent(path) or (current is not None and previous.get(name) == digest(current)):
            pending[name] = digest(content)
    write_json(
        manifest,
        {
            "owned": previous,
            "pending": pending,
        },
    )
    owned: dict[str, str] = {}
    for name, content in generated.items():
        path = folder / name
        if name in pending and install_export(path, content, previous.get(name)):
            owned[name] = pending[name]
        else:
            preserved.append(path)
    write_json(manifest, {"owned": owned})
    return sorted(preserved)
