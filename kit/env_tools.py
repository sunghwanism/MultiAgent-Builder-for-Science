import os
from pathlib import Path

CLIS = ("claude", "codex", "agy")
SYSTEMS = ("macos", "linux", "wsl", "windows")
HERDR_SETUP = (
    "git@github.com:sunghwanism/herdr-setup.git",
    "https://github.com/sunghwanism/herdr-setup.git",
)
OBSIDIAN = "https://obsidian.md/download"
INSTALL = {
    "uv": "curl -LsSf https://astral.sh/uv/install.sh | sh",
    "claude": "curl -fsSL https://claude.ai/install.sh | bash",
    "codex": "curl -fsSL https://chatgpt.com/codex/install.sh | sh",
    "agy": "curl -fsSL https://antigravity.google/cli/install.sh | bash",
    "graphify": "uv tool install graphifyy",
}
LOGIN_STATUS = {
    "claude": ["claude", "auth", "status"],
    "codex": ["codex", "login", "status"],
    "agy": ["agy", "login", "--status"],
}
LOGIN = {"claude": "claude auth login", "codex": "codex login", "agy": "agy login"}
API_BILLING = {
    "claude": " (API billing: claude auth login --console)",
    "codex": " (API billing: codex login --with-api-key, key on stdin)",
    "agy": "",
}
HERDR_NAME = {"claude": "claude", "codex": "codex", "agy": "antigravity-cli"}
GRAPHIFY_NAME = {"claude": "claude", "codex": "codex", "agy": "antigravity"}
SKILLS = {"claude": ".claude/skills", "codex": ".codex/skills", "agy": ".gemini/config/skills"}

NO_CHOICE = (
    "the user has not chosen yet. Do not guess: ask which services they will use "
    f"({', '.join(CLIS)}), then run again with --clis <chosen>."
)
USE_WSL = (
    "native Windows is not supported. Run `wsl --install` in PowerShell, "
    "clone this repository inside WSL and run again there with --os wsl."
)
HERDR_EFFECTS = (
    "herdr runs herdr-setup: herdr, its skill, integrations, plugins, shortcuts and graphify. "
    "It can add to ~/.claude/CLAUDE.md and ~/.config/herdr/config.toml (with backups) "
    "and installs Rust for one plugin unless HERDR_SETUP_NO_RUST=1 is set."
)


def add_local_bin() -> bool:
    local = str(Path.home() / ".local/bin")
    if local in os.environ["PATH"].split(os.pathsep):
        return False
    os.environ["PATH"] = f"{local}{os.pathsep}{os.environ['PATH']}"
    return Path(local).is_dir()
