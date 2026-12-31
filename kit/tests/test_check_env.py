import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT))

from kit import check_env

SYSTEM = check_env.detected_system()


@pytest.fixture
def machine(tmp_path):
    binaries = tmp_path / "bin"
    binaries.mkdir()

    def add(name, body="exit 0"):
        file = binaries / name
        file.write_text(f"#!/bin/sh\n{body}\n")
        file.chmod(0o755)

    def run(*args):
        env = {"HOME": str(tmp_path), "PATH": f"{binaries}:/usr/bin:/bin"}
        return subprocess.run(
            [sys.executable, str(ROOT / "kit/check_env.py"), *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            env=env,
        )

    add("git")
    add("brew")
    add("flatpak", "exit 1")
    return add, run


@pytest.mark.parametrize("args", [(), ("--os", SYSTEM)])
def test_a_missing_choice_is_sent_back_to_the_user(machine, args):
    done = machine[1](*args)
    assert done.returncode == 2 and "ask which services" in done.stderr


def test_a_system_that_does_not_match_the_machine_stops(machine):
    other = "linux" if SYSTEM == "macos" else "macos"
    done = machine[1]("--os", other, "--clis", "claude")
    assert done.returncode == 2 and f"this machine is {SYSTEM}" in done.stderr


def test_windows_is_sent_to_wsl(machine):
    done = machine[1]("--os", "windows", "--clis", "claude")
    assert done.returncode == 2 and "wsl --install" in done.stderr


def test_only_the_chosen_services_are_checked(machine):
    done = machine[1]("--clis", "codex")
    assert done.returncode == 1
    assert "missing  codex-login [human]: codex login" in done.stdout
    assert "claude-login" not in done.stdout and "agy" not in done.stdout


def test_an_installed_but_signed_out_service_is_left_to_the_human(machine):
    add, run = machine
    add("claude", '[ "$1" = --version ]')
    done = run("--os", SYSTEM, "--clis", "claude")
    assert "ok       claude\n" in done.stdout
    assert "missing  claude-login [human]" in done.stdout
    refused = run("--os", SYSTEM, "--clis", "claude", "--install", "claude-login")
    assert refused.returncode == 2 and "cannot install claude-login" in refused.stderr


def test_only_approved_items_are_installed_without_a_prompt(machine, tmp_path):
    add, run = machine
    add("uv", f'echo "$@" >> {tmp_path}/uv.log')
    add("graphify", '[ "$1" = --version ] && exit 1; exit 0')
    run("--os", SYSTEM, "--clis", "claude", "--install", "graphify")
    log = (tmp_path / "uv.log").read_text().splitlines()
    assert log.count("tool install graphifyy") == 1
    assert not (tmp_path / ".local/bin/claude").exists()


def test_a_failed_download_is_reported(machine):
    add, run = machine
    add("curl", "exit 22")
    done = run("--os", SYSTEM, "--clis", "codex", "--install", "codex")
    assert done.returncode == 1 and "failed   codex" in done.stdout


def test_install_without_names_refuses_to_run_without_a_terminal(machine):
    done = machine[1]("--os", SYSTEM, "--clis", "claude", "--install")
    assert done.returncode == 2 and "pass the approved names" in done.stderr


def test_everything_present_is_ready(monkeypatch, capsys):
    items = [check_env.Item("git", True, ""), check_env.Item("obsidian", True, "")]
    monkeypatch.setitem(os.environ, "HERDR_ENV", "1")
    assert check_env.report(items, "linux", ["codex"], False) == 0
    assert "environment: ready (linux; codex)" in capsys.readouterr().out


@pytest.mark.parametrize(("status", "linked"), [("current (v4)", True), ("not installed", False)])
def test_herdr_integration_uses_its_own_name_for_agy(status, linked):
    item = check_env.connections("agy", f"antigravity-cli: {status} (/x)\n")[0]
    assert item.ok is linked


def test_headless_linux_still_needs_obsidian(monkeypatch, capsys):
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setattr(check_env, "has_obsidian", lambda system: False)
    assert check_env.report([check_env.obsidian("linux")], "linux", ["codex"], False) == 1
    assert "missing  obsidian" in capsys.readouterr().out


@pytest.mark.parametrize("ssh_works", [True, False])
def test_herdr_setup_is_cloned_over_ssh_first(machine, tmp_path, ssh_works):
    add, run = machine
    log = tmp_path / "git.log"
    refuse = "" if ssh_works else 'case "$*" in *git@*) exit 128 ;; esac'
    add(
        "git",
        f"""[ "$1" = clone ] || exit 0
echo "$5" >> {log}
{refuse}
echo 'touch "$HOME/installed"' > $6/install.sh""",
    )
    add("claude")
    run("--os", SYSTEM, "--clis", "claude", "--install", "herdr")
    assert log.read_text().split() == list(check_env.HERDR_SETUP[: 1 if ssh_works else 2])
    assert (tmp_path / "installed").exists()


def test_every_chosen_service_needs_the_graphify_skill(machine, tmp_path):
    skill = tmp_path / ".claude/skills/graphify/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("graphify")
    done = machine[1]("--os", SYSTEM, "--clis", "claude", "agy")
    assert "ok       claude-graphify" in done.stdout
    assert "missing  agy-graphify [agent]: graphify install --platform antigravity" in done.stdout


def test_herdr_waits_until_every_chosen_service_is_signed_in(machine, tmp_path):
    add, run = machine
    add("git", f'[ "$1" = clone ] && touch {tmp_path}/cloned; exit 0')
    add("claude")
    add("codex", '[ "$1" = --version ]')
    done = run("--os", SYSTEM, "--clis", "claude", "codex", "--install", "herdr")
    assert done.returncode == 1 and not (tmp_path / "cloned").exists()
    assert "blocked  herdr: not signed in to codex." in done.stdout
    assert "           codex login" in done.stdout
