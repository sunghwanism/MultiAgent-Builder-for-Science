from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kit.env_tools import (
    API_BILLING,
    CLIS,
    GRAPHIFY_NAME,
    HERDR_EFFECTS,
    HERDR_NAME,
    HERDR_SETUP,
    INSTALL,
    LOGIN,
    LOGIN_STATUS,
    NO_CHOICE,
    OBSIDIAN,
    SKILLS,
    SYSTEMS,
    USE_WSL,
    add_local_bin,
)


class Item(NamedTuple):
    name: str
    ok: bool
    fix: str
    by: str = "agent"


def output(command: list[str]) -> str | None:
    try:
        done = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def detected_system() -> str:
    if sys.platform == "darwin":
        return "macos"
    if sys.platform == "win32":
        return "windows"
    return "wsl" if "microsoft" in platform.release().lower() else "linux"


def tool(name: str, fix: str, by: str = "agent") -> Item:
    return Item(name, output([name, "--version"]) is not None, fix, by)


def has_obsidian(system: str) -> bool:
    if system == "macos":
        folders = (Path("/Applications"), Path.home() / "Applications")
        return any((folder / "Obsidian.app").is_dir() for folder in folders)
    if system == "wsl":
        users = Path("/mnt/c/Users")
        places = ("Programs/Obsidian", "Obsidian")
        return any(any(users.glob(f"*/AppData/Local/{at}/Obsidian.exe")) for at in places)
    flatpak = ["flatpak", "info", "md.obsidian.Obsidian"]
    return bool(shutil.which("obsidian")) or output(flatpak) is not None


def obsidian(system: str) -> Item:
    fix, by = f"download from {OBSIDIAN}", "human"
    if system == "macos" and shutil.which("brew"):
        fix, by = "brew install --cask obsidian", "agent"
    elif system == "wsl":
        fix = "in Windows PowerShell: winget install Obsidian.Obsidian"
    elif system == "linux" and shutil.which("flatpak"):
        fix, by = "flatpak install -y flathub md.obsidian.Obsidian", "agent"
    return Item("obsidian", has_obsidian(system), fix, by)


def service(cli: str) -> list[Item]:
    login = Item(
        f"{cli}-login",
        output(LOGIN_STATUS[cli]) is not None,
        LOGIN[cli] + API_BILLING[cli],
        "human",
    )
    return [tool(cli, INSTALL[cli]), login]


def connections(cli: str, integrations: str) -> list[Item]:
    herdr, graphify = HERDR_NAME[cli], GRAPHIFY_NAME[cli]
    linked = any(
        line.startswith(f"{herdr}: ") and not line.startswith(f"{herdr}: not installed")
        for line in integrations.splitlines()
    )
    skill = Path.home() / SKILLS[cli] / "graphify/SKILL.md"
    items = [
        Item(f"{cli}-herdr", linked, f"herdr integration install {herdr}"),
        Item(f"{cli}-graphify", skill.is_file(), f"graphify install --platform {graphify}"),
    ]
    if cli == "claude":
        folder = "~/.claude/skills/herdr"
        present = (Path.home() / ".claude/skills/herdr/SKILL.md").is_file()
        fix = f"mkdir -p {folder} && herdr --skill > {folder}/SKILL.md"
        items.append(Item("claude-herdr-skill", present, fix))
    return items


def check(system: str, clis: list[str], no_obsidian: bool = False) -> list[Item]:
    git = "xcode-select --install" if system == "macos" else "install git with the package manager"
    items = [tool("git", git, "human"), tool("uv", INSTALL["uv"])]
    for cli in clis:
        items += service(cli)
    items += [tool("herdr", f"herdr-setup from {HERDR_SETUP[0]} (HTTPS without an SSH key)")]
    items += [tool("graphify", INSTALL["graphify"])]
    integrations = output(["herdr", "integration", "status"]) or ""
    for cli in clis:
        items += connections(cli, integrations)
    if not no_obsidian:
        items.append(obsidian(system))
    return items


def herdr_setup() -> bool:
    env = {"GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o ConnectTimeout=15", **os.environ}
    with tempfile.TemporaryDirectory() as folder:
        for url in HERDR_SETUP:
            clone = ["git", "clone", "-q", "--depth", "1", url, folder]
            done = subprocess.run(clone, stdin=subprocess.DEVNULL, env=env, check=False)
            if done.returncode == 0:
                install = ["sh", f"{folder}/install.sh"]
                return subprocess.run(install, check=False).returncode == 0
    print("could not clone herdr-setup")
    return False


def run_fix(item: Item) -> bool:
    print(f"==> {item.name}: {item.fix}", flush=True)
    if item.name == "herdr":
        return herdr_setup()
    done = subprocess.run(
        ["bash", "-o", "pipefail", "-c", item.fix], stdin=subprocess.DEVNULL, check=False
    )
    return done.returncode == 0


def herdr_blocked(items: list[Item]) -> str:
    waiting = [item for item in items if item.name.endswith("-login") and not item.ok]
    if not waiting:
        return ""
    names = ", ".join(item.name.removesuffix("-login") for item in waiting)
    steps = "\n".join(f"           {item.fix}" for item in waiting)
    return (
        f"blocked  herdr: not signed in to {names}. herdr was not installed, because it can\n"
        "         only connect to a service after its first sign-in. The user signs in from\n"
        f"         their own terminal, then herdr can be installed:\n{steps}"
    )


def install_approved(system: str, clis: list[str], names: list[str], no_obsidian: bool) -> bool:
    for known in check(system, clis, no_obsidian):
        if known.name not in names:
            continue
        current = check(system, clis, no_obsidian)
        item = next(now for now in current if now.name == known.name)
        if item.name == "herdr" and (reason := herdr_blocked(current)):
            print(f"{reason}\n         Nothing after herdr was installed.")
            return False
        if (item.name == "herdr" or not item.ok) and not run_fix(item):
            print(f"failed   {item.name}: nothing after it was installed")
            return False
    return True


def confirm(question: str) -> bool:
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


def declined_obsidian(item: Item) -> bool:
    action = f"run `{item.fix}`" if item.by == "agent" else "install manually"
    answer = input(f"obsidian: {action}? [y/n, n skips Obsidian] ").strip().lower()
    if answer in ("n", "no"):
        return True
    if item.by == "human":
        print(f"obsidian: {item.fix}")
    elif answer in ("y", "yes"):
        run_fix(item)
    return False


def install_asking(system: str, clis: list[str], no_obsidian: bool) -> bool:
    for known in check(system, clis, no_obsidian):
        current = check(system, clis, no_obsidian)
        item = next(now for now in current if now.name == known.name)
        if item.ok:
            continue
        if item.name == "herdr":
            if reason := herdr_blocked(current):
                print(reason)
                continue
            print(HERDR_EFFECTS)
        if item.name == "obsidian":
            return declined_obsidian(item)
        elif item.name.endswith("-login"):
            if confirm(f"{item.name}: run `{item.fix}`?"):
                subprocess.run(LOGIN[item.name.removesuffix("-login")].split(), check=False)
        elif item.by == "human":
            print(f"{item.name}: {item.fix}")
        elif confirm(f"{item.name}: run `{item.fix}`?"):
            run_fix(item)
    return no_obsidian


def report(
    items: list[Item], system: str, clis: list[str], path_changed: bool, no_obsidian: bool = False
) -> int:
    for item in items:
        state = "ok" if item.ok else "missing"
        print(f"{state:<8} {item.name}" + ("" if item.ok else f" [{item.by}]: {item.fix}"))
    if path_changed:
        print("note     ~/.local/bin was not on PATH: open a new terminal before going on")
    absent = {item.name for item in items if not item.ok}
    if "herdr" in absent:
        print(f"note     {HERDR_EFFECTS}")
    again = f"python3 kit/check_env.py --os {system} --clis {' '.join(clis)}"
    if no_obsidian:
        again += " --no-obsidian"
        print("skipped  obsidian (--no-obsidian)")
    if absent:
        print(
            "next     Show the user every line above that is not ok and get a yes for each.\n"
            "         [agent] items: install the approved ones, services before herdr, with\n"
            f"         {again} --install <names>\n"
            "         [human] items: the user does these in their own terminal. Never ask for\n"
            "         a password, key or code. Services must be logged in before herdr.\n"
            f"         Then run again: {again}"
        )
        return 1
    if os.environ.get("HERDR_ENV") != "1":
        print("note     not inside herdr: run `herdr` in the project before using the agent team")
    print(f"environment: ready ({system}; {', '.join(clis)})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Check and install the agent environment")
    parser.add_argument("--os", choices=SYSTEMS, dest="system")
    parser.add_argument(
        "--no-obsidian", action="store_true", help="skip Obsidian checks and installation"
    )
    parser.add_argument("--clis", nargs="+", choices=CLIS)
    parser.add_argument(
        "--install", nargs="*", metavar="NAME", help="items the user approved; no name asks each"
    )
    args = parser.parse_args()
    if not args.clis:
        parser.error(NO_CHOICE)
    found = detected_system()
    args.system = args.system or found
    if "windows" in (found, args.system):
        parser.error(USE_WSL)
    if args.system != found:
        parser.error(f"--os {args.system} was given but this machine is {found}: ask the user")
    clis = list(dict.fromkeys(args.clis))
    path_changed = add_local_bin()
    finished = True
    if args.install:
        allowed = {
            item.name for item in check(args.system, clis, args.no_obsidian) if item.by == "agent"
        }
        if unknown := sorted(set(args.install) - allowed):
            parser.error(f"cannot install {', '.join(unknown)}: choose from {sorted(allowed)}")
        finished = install_approved(args.system, clis, args.install, args.no_obsidian)
    elif args.install is not None:
        if not sys.stdin.isatty():
            parser.error("--install without names needs a terminal: pass the approved names")
        args.no_obsidian = install_asking(args.system, clis, args.no_obsidian)
    status = report(
        check(args.system, clis, args.no_obsidian),
        args.system,
        clis,
        path_changed,
        args.no_obsidian,
    )
    return status if finished else 1


if __name__ == "__main__":
    raise SystemExit(main())
