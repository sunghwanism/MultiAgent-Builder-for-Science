import subprocess
import tomllib
from pathlib import Path
from typing import Any

PLACEHOLDER = "<FILL"
BUILDER_PATHS = ("custom", "changes")


def root() -> Path:
    return Path(__file__).resolve().parents[1]


def lookup(file: str, key: str, default: Any = None) -> Any:
    value: Any = tomllib.loads((root() / file).read_text())
    for part in key.split("."):
        if part not in value:
            if default is not None:
                return default
            raise SystemExit(f"{file}: missing {key}")
        value = value[part]
    if PLACEHOLDER in str(value):
        raise SystemExit(f"{file}: fill in {key} first (skill: setup-project)")
    return value


def setting(key: str) -> Any:
    return lookup("project.toml", key)


def intent(key: str, default: Any = None) -> Any:
    return lookup("intent/intent.toml", key, default)


def target() -> Path:
    return (root() / setting("target.root")).resolve()


def installed() -> Path:
    return path("changes") / "installed.json"


def path(name: str) -> Path:
    base = root() if name in BUILDER_PATHS else target()
    return base / setting(f"paths.{name}")


def git(*args: str, cwd: Path | None = None) -> list[str]:
    done = subprocess.run(
        ["git", *args], cwd=cwd or root(), capture_output=True, text=True, check=True
    )
    return done.stdout.splitlines()


def files(base: Path | None = None) -> list[str]:
    if base and not (base / ".git").exists():
        raise SystemExit(f"{base} is not the top of a git repository: check target.root")
    return sorted(set(git("ls-files", "--cached", "--others", "--exclude-standard", cwd=base)))
