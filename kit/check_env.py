from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

CLIS = ("claude", "codex", "agy")
HERDR_SETUP = (
    "git@github.com:sunghwanism/herdr-setup.git",
    "https://github.com/sunghwanism/herdr-setup.git",
)
INSTALL = {
    "uv": "curl -LsSf https://astral.sh/uv/install.sh | sh",
    "claude": "curl -fsSL https://claude.ai/install.sh | bash",
    "codex": "curl -fsSL https://chatgpt.com/codex/install.sh | sh",
    "agy": "curl -fsSL https://antigravity.google/cli/install.sh | bash",
    "graphify": "uv tool install graphifyy",
}
LOGIN = {
    "claude": (["claude", "auth", "status"], ["claude", "auth", "login"]),
    "codex": (["codex", "login", "status"], ["codex", "login"]),
    "agy": (["agy", "login", "--status"], ["agy", "login"]),
}

NO_CHOICE = (
    "no service chosen. Do not guess: ask the user which of "
    f"{', '.join(CLIS)} they will use, then run again with --clis <chosen>."
)


class Item(NamedTuple):
    name: str
    ok: bool
    fix: str = ""
    required: bool = True


def succeeds(command: list[str]) -> bool:
    try:
        done = subprocess.run(
            command, stdin=subprocess.DEVNULL, capture_output=True, timeout=60, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def has_obsidian() -> bool:
    apps = [Path("/Applications/Obsidian.app"), Path.home() / "Applications/Obsidian.app"]
    return bool(shutil.which("obsidian")) or any(app.is_dir() for app in apps)


def tool(name: str, fix: str) -> Item:
    return Item(name, bool(shutil.which(name)) and succeeds([name, "--version"]), fix)


def check(clis: list[str]) -> list[Item]:
    mac = sys.platform == "darwin"
    git_fix = "xcode-select --install" if mac else "install git with your package manager"
    items = [tool("git", git_fix), tool("uv", INSTALL["uv"])]
    for cli in clis:
        installed = tool(cli, INSTALL[cli])
        items.append(installed)
        if installed.ok:
            status, login = LOGIN[cli]
            items.append(Item(f"{cli} login", succeeds(status), " ".join(login)))
    setup = f"python3 kit/check_env.py --clis {' '.join(clis)} --herdr-setup"
    skill = Path.home() / ".claude/skills/herdr/SKILL.md"
    items.append(tool("herdr", setup))
    if "claude" in clis:
        items.append(Item("herdr skill", skill.is_file(), setup))
    items.append(tool("graphify", INSTALL["graphify"]))
    obsidian_fix = "brew install --cask obsidian" if mac else "https://obsidian.md/download"
    items.append(Item("obsidian", has_obsidian(), obsidian_fix, required=False))
    return items


def confirm(question: str) -> bool:
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def herdr_setup() -> bool:
    print(
        "herdr-setup installs herdr, its skill, integrations, plugins, shortcuts and graphify.\n"
        "It can add to ~/.claude/CLAUDE.md and ~/.config/herdr/config.toml (with backups),\n"
        "and installs Rust for one plugin unless HERDR_SETUP_NO_RUST=1 is set."
    )
    if not confirm(f"Run {HERDR_SETUP[0]} install.sh?"):
        return False
    with tempfile.TemporaryDirectory() as folder:
        for url in HERDR_SETUP:
            clone = ["git", "clone", "-q", "--depth", "1", url, folder]
            if subprocess.run(clone, stdin=subprocess.DEVNULL, check=False).returncode == 0:
                return subprocess.run(["sh", f"{folder}/install.sh"], check=False).returncode == 0
    print("could not clone herdr-setup")
    return False


def repair(item: Item) -> None:
    if item.name in ("herdr", "herdr skill"):
        herdr_setup()
    elif item.name.endswith(" login"):
        if confirm(f"{item.name}: run `{item.fix}`?"):
            subprocess.run(LOGIN[item.name.split()[0]][1], check=False)
    elif item.fix.startswith(("http", "install ")):
        print(f"{item.name}: {item.fix}")
    elif item.fix.startswith("brew ") and not shutil.which("brew"):
        print(f"{item.name}: download from https://obsidian.md/download")
    elif confirm(f"{item.name}: run `{item.fix}`?"):
        subprocess.run(["sh", "-c", item.fix], check=False)


def install(clis: list[str]) -> None:
    offered: set[str] = set()
    while missing := [i for i in check(clis) if not i.ok and i.name not in offered]:
        item = missing[0]
        herdr = {"herdr", "herdr skill"}
        offered |= herdr if item.name in herdr else {item.name}
        repair(item)
        local = str(Path.home() / ".local/bin")
        if local not in os.environ["PATH"].split(os.pathsep):
            os.environ["PATH"] = f"{local}{os.pathsep}{os.environ['PATH']}"


def report(items: list[Item]) -> int:
    for item in items:
        if item.ok:
            print(f"ok       {item.name}")
        else:
            state = "missing " if item.required else "optional"
            print(f"{state} {item.name}: {item.fix}")
    if os.environ.get("HERDR_ENV") != "1":
        print("note     not inside herdr: run `herdr` in the project before using the agent team")
    return 1 if any(item.required and not item.ok for item in items) else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the agent environment")
    parser.add_argument("--clis", nargs="+", choices=CLIS)
    parser.add_argument("--install", action="store_true", help="ask before each fix")
    parser.add_argument("--herdr-setup", action="store_true", help="run herdr-setup again")
    args = parser.parse_args()
    if not args.clis:
        parser.error(NO_CHOICE)
    if args.herdr_setup:
        herdr_setup()
    if args.install:
        install(args.clis)
    return report(check(args.clis))


if __name__ == "__main__":
    raise SystemExit(main())
