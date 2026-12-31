import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TEMPLATE = Path(__file__).parent
FOLDERS = [".claude", "docs", "intent", "kit", "rules", "skills", "template"]
FILES = ["AGENTS.md", "README.md", ".gitignore", "team.toml"]
CASES = """import torch
from torch import nn

from kit.case import Case


class Attention(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.project = nn.Linear(8, 24)
        self.head = nn.Linear(8, 4)

    def forward(self, x):
        q, k, v = self.project(x).unsqueeze(1).chunk(3, dim=-1)
        mixed = nn.functional.scaled_dot_product_attention(q, k, v)
        return self.head(mixed.squeeze(1))


class Dead(Attention):
    def __init__(self) -> None:
        super().__init__()
        self.unused = nn.Linear(2, 2)


class Skewed(Attention):
    def forward(self, x):
        return super().forward(x) * 1.05


def build(model):
    x = torch.randn(4, 6, 8)
    y = torch.randn(4, 6, 4)
    return Case(model, (x,), y, nn.functional.mse_loss)


def reference():
    return build(Attention())


def same_math():
    return build(Attention())


def skewed():
    return build(Skewed())


def dead():
    return build(Dead())
"""


class Project:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.bin = root / "fake_bin"

    def run(self, script: str, *args: object, **env: str) -> subprocess.CompletedProcess[str]:
        path = f"{self.bin}{os.pathsep}{os.environ['PATH']}"
        return subprocess.run(
            [sys.executable, script, *map(str, args)],
            cwd=self.root,
            env={**os.environ, "PATH": path, **env},
            capture_output=True,
            text=True,
        )

    def write(self, name: str, content: str) -> Path:
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content)
        return file

    def report(self, kind: str) -> dict:
        return json.loads((self.root / f"runs/reports/H001/{kind}.json").read_text())


@pytest.fixture
def workspace(tmp_path: Path) -> Project:
    ignore = shutil.ignore_patterns("__pycache__", "H[0-9]*.md", "queue.md", "custom", "changes")
    for folder in FOLDERS:
        shutil.copytree(TEMPLATE / folder, tmp_path / folder, symlinks=True, ignore=ignore)
    for name in FILES:
        shutil.copy(TEMPLATE / name, tmp_path / name)
    shutil.copy(TEMPLATE / "kit/testing/project.toml", tmp_path / "project.toml")
    shutil.copy(TEMPLATE / "kit/testing/intent.toml", tmp_path / "intent/intent.toml")
    project = Project(tmp_path)
    project.write("src/models/cases.py", CASES)
    for split in ["train", "validation", "test"]:
        project.write(f"data/{split}.txt", f"{split}-1\n{split}-2\n")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return project
