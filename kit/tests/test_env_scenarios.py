import os
import pty
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
START = """import sys
from kit import check_env
system = sys.argv.pop(1)
check_env.detected_system = lambda: system
raise SystemExit(check_env.main())
"""
SERVICE = """#!/bin/sh
case "$*" in
  --version) exit 0 ;;
  "{status}") test -f "$HOME/in-{name}" ;;
  "{login}") touch "$HOME/in-{name}" ;;
esac
"""
WORDS = {
    "claude": ("auth status", "auth login"),
    "codex": ("login status", "login"),
    "agy": ("login --status", "login"),
}
HERDR = """#!/bin/sh
case "$1 $2" in
  "integration status") cat "$HOME/linked" 2>/dev/null; exit 0 ;;
  "integration install") echo "$3: current (v1)" >> "$HOME/linked" ;;
  "--skill ") echo skill ;;
esac
"""
GRAPHIFY = """#!/bin/sh
case "$3" in
  claude) at=.claude/skills ;;
  codex) at=.codex/skills ;;
  antigravity) at=.gemini/config/skills ;;
  *) exit 0 ;;
esac
mkdir -p "$HOME/$at/graphify" && touch "$HOME/$at/graphify/SKILL.md"
"""


class Machine:
    def __init__(self, home: Path) -> None:
        self.home = home
        self.bin = home / "bin"
        self.local = home / ".local/bin"
        self.store = home / "store"
        for folder in (self.bin, self.local, self.store):
            folder.mkdir(parents=True)
        for name, (status, login) in WORDS.items():
            self.program(self.store, name, SERVICE.format(name=name, status=status, login=login))
        self.program(self.store, "herdr", HERDR)
        self.program(self.store, "graphify", GRAPHIFY)
        copy = 'cp "$HOME/store/{0}" "$HOME/.local/bin/{0}"'
        uv = f'#!/bin/sh\n[ "$1" = tool ] || exit 0\n{copy.format("graphify")}\n'
        self.program(self.store, "uv", uv)
        self.program(
            self.bin,
            "curl",
            '#!/bin/sh\necho "$*" >> "$HOME/log"\ncase "$*" in\n'
            "*astral.sh*) n=uv ;;\n*claude.ai*) n=claude ;;\n"
            "*chatgpt.com*) n=codex ;;\n*antigravity*) n=agy ;;\nesac\n"
            'echo "cp $HOME/store/$n $HOME/.local/bin/$n"\n',
        )
        self.program(
            self.bin,
            "git",
            '#!/bin/sh\n[ "$1" = clone ] || exit 0\necho "$5" >> "$HOME/log"\n'
            f"echo '{copy.format('herdr')}' > \"$6/install.sh\"\n",
        )
        self.program(
            self.bin,
            "flatpak",
            '#!/bin/sh\n[ "$1" = install ] || exit 1\n'
            'echo "#!/bin/sh" > "$HOME/bin/obsidian"; chmod +x "$HOME/bin/obsidian"\n',
        )

    def program(self, folder: Path, name: str, text: str) -> None:
        file = folder / name
        file.write_text(text)
        file.chmod(0o755)

    def has(self, *names: str) -> None:
        for name in names:
            self.program(self.local, name, (self.store / name).read_text())

    def sign_in(self, *names: str) -> None:
        for name in names:
            (self.home / f"in-{name}").touch()

    def log(self) -> str:
        file = self.home / "log"
        return file.read_text() if file.exists() else ""

    def command(self, system: str, args: tuple[str, ...]) -> dict:
        env = {
            "HOME": str(self.home),
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "PYTHONPATH": str(ROOT),
            "DISPLAY": ":0",
        }
        line = [sys.executable, "-c", START, system, "--os", system, "--clis", *args]
        return {"args": line, "env": env}

    def run(self, *args: str, system: str = "linux") -> subprocess.CompletedProcess[str]:
        call = self.command(system, args)
        return subprocess.run(**call, stdin=subprocess.DEVNULL, capture_output=True, text=True)

    def type(self, answers: str, *args: str) -> subprocess.CompletedProcess[str]:
        screen, keyboard = pty.openpty()
        os.write(screen, answers.encode())
        done = subprocess.run(
            **self.command("linux", args), stdin=keyboard, capture_output=True, text=True
        )
        os.close(screen)
        os.close(keyboard)
        return done


@pytest.fixture
def machine(tmp_path):
    return Machine(tmp_path)


def missing(output: str) -> set[str]:
    return {line.split()[1] for line in output.splitlines() if line.startswith("missing ")}


@pytest.mark.parametrize("chosen", [("claude",), ("codex",), ("agy",), ("claude", "codex", "agy")])
def test_an_empty_machine_becomes_ready_in_two_rounds(machine, chosen):
    first = machine.run(*chosen, "--install", "uv", *chosen)
    assert first.returncode == 1
    assert {f"{cli}-login" for cli in chosen} <= missing(first.stdout)
    assert not {"uv", *chosen} & missing(first.stdout)
    machine.sign_in(*chosen)
    second = machine.run(*chosen)
    names = missing(second.stdout)
    done = machine.run(*chosen, "--install", *names)
    assert done.returncode == 0, done.stdout
    assert f"environment: ready (linux; {', '.join(chosen)})" in done.stdout
    assert machine.run(*chosen).returncode == 0


def test_only_the_signed_out_service_is_named(machine):
    machine.has("uv", "claude", "codex", "agy")
    machine.sign_in("claude", "agy")
    done = machine.run("claude", "codex", "agy", "--install", "herdr")
    assert "not signed in to codex." in done.stdout and "herdr-setup" not in machine.log()


def test_an_expired_login_blocks_a_herdr_rerun(machine):
    machine.has("uv", "claude", "herdr")
    assert "blocked  herdr" in machine.run("claude", "--install", "herdr").stdout
    machine.sign_in("claude")
    machine.run("claude", "--install", "herdr")
    assert "herdr-setup" in machine.log()


def test_a_signed_out_service_that_was_not_chosen_does_not_matter(machine):
    machine.has("uv", "claude", "codex")
    machine.sign_in("claude")
    done = machine.run("claude", "--install", "herdr")
    assert "blocked" not in done.stdout and "herdr" not in missing(done.stdout)


def test_items_before_herdr_stay_and_items_after_it_wait(machine):
    machine.has("claude")
    done = machine.run("claude", "--install", "graphify", "herdr", "uv")
    assert "uv" not in missing(done.stdout)
    assert {"herdr", "graphify"} <= missing(done.stdout)


def test_nothing_is_installed_by_a_plain_check(machine):
    machine.run("claude", "codex")
    assert machine.log() == "" and not list(machine.local.iterdir())


def test_one_bad_name_stops_the_whole_install(machine):
    done = machine.run("claude", "--install", "uv", "codex")
    assert done.returncode == 2 and "cannot install codex" in done.stderr
    assert machine.log() == ""


def test_a_service_named_twice_is_handled_once(machine):
    assert machine.run("claude", "claude").stdout.count(" claude-login ") == 1


def test_a_failed_herdr_setup_is_not_called_ready(machine):
    machine.has("uv", "claude")
    machine.sign_in("claude")
    machine.program(machine.bin, "git", '#!/bin/sh\n[ "$1" != clone ]\n')
    done = machine.run("claude", "--install", "herdr")
    assert done.returncode == 1
    assert "could not clone herdr-setup" in done.stdout and "failed   herdr" in done.stdout


def test_a_person_can_do_everything_from_a_terminal(machine):
    done = machine.type("y\n" * 20, "claude", "--install")
    assert done.returncode == 0, done.stdout
    assert (machine.home / "in-claude").exists()


def test_a_person_who_skips_the_login_cannot_get_herdr(machine):
    machine.has("uv", "claude")
    done = machine.type("n\n" + "y\n" * 20, "claude", "--install")
    assert done.returncode == 1 and "blocked  herdr" in done.stdout
    assert "herdr-setup" not in machine.log()
    assert "graphify" not in missing(done.stdout)


def test_wsl_leaves_obsidian_to_the_user_on_windows(machine):
    done = machine.run("claude", system="wsl")
    assert "missing  obsidian [human]: in Windows PowerShell: winget install" in done.stdout


def test_opt_out_survives_retries_and_keeps_graphify_required(machine):
    args = ("claude", "--no-obsidian")
    first = machine.run(*args, "--install", "uv", "claude")
    assert "obsidian" not in missing(first.stdout)
    assert "graphify" in missing(first.stdout)
    assert "--no-obsidian --install <names>" in first.stdout
    machine.sign_in("claude")
    done = machine.run(*args, "--install", *missing(machine.run(*args).stdout))
    assert done.returncode == 0, done.stdout
    assert missing(machine.run("claude").stdout) == {"obsidian"}
    assert machine.run(*args, "--install", "obsidian").returncode == 2


def test_terminal_decline_skips_obsidian(machine):
    done = machine.type("y\n" * 20, "claude", "--no-obsidian", "--install")
    assert done.returncode == 0, done.stdout
    declined = machine.type("n\n", "claude", "--install")
    assert declined.returncode == 0 and "skipped  obsidian" in declined.stdout
    assert missing(machine.run("claude").stdout) == {"obsidian"}
