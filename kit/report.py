import hashlib
import json
import platform
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from kit import project

CODE = {".py", ".toml", ".yaml", ".yml", ".sh", ".c", ".cc", ".cpp", ".h", ".hpp", ".cu", ".cuh"}


def revision() -> str:
    skipped = tuple(f"{project.setting(f'paths.{name}')}/" for name in ("runs", "hypotheses"))
    hasher = hashlib.sha256()
    for name in project.files(project.target()):
        file = project.target() / name
        if file.suffix in CODE and file.is_file() and not name.startswith(skipped):
            hasher.update(name.encode() + b"\0" + file.read_bytes())
    return hasher.hexdigest()[:12]


def location(hypothesis: str, kind: str) -> Path:
    return project.path("reports") / hypothesis / f"{kind}.json"


def digest_file(file: Path) -> Path:
    return file.with_name(file.name + ".sha256")


def verified(file: Path) -> bytes | None:
    try:
        data = file.read_bytes()
        return data if digest_file(file).read_text() == hashlib.sha256(data).hexdigest() else None
    except (OSError, UnicodeError):
        return None


def save(hypothesis: str, kind: str, passed: bool, body: dict[str, Any]) -> int:
    record = {
        "kind": kind,
        "hypothesis": hypothesis,
        "passed": passed,
        "revision": revision(),
        "python": platform.python_version(),
        "host": platform.platform(),
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        **body,
    }
    target = location(hypothesis, kind)
    target.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(record, indent=2) + "\n").encode()
    target.write_bytes(data)
    digest_file(target).write_text(hashlib.sha256(data).hexdigest())
    print(json.dumps(record, indent=2))
    print(f"{'PASS' if passed else 'FAIL'} {kind} -> {target.relative_to(project.target())}")
    return 0 if passed else 1
