import pytest

PREFLIGHT = "skills/coding-for-model/scripts/preflight.py"


@pytest.mark.parametrize(
    ("case", "failed"),
    [("reference", []), ("dead", ["gradient_reaches_every_parameter"])],
)
def test_preflight_names_what_is_broken(workspace, case, failed):
    options = ["--hypothesis", "H001", "--case", f"src.models.cases:{case}", "--device", "cpu"]
    done = workspace.run(PREFLIGHT, *options)
    record = workspace.report("preflight")
    assert record["optimizer"]["name"] == "Adam"
    assert "fallback" in record["optimizer"]["source"]
    checks = record["checks"]
    assert [name for name, passed in checks.items() if not passed] == failed, done.stderr
    assert done.returncode == (1 if failed else 0)


def test_login_node_is_refused(workspace, monkeypatch):
    workspace.write("fake_bin/sbatch", "#!/bin/sh\n").chmod(0o755)
    monkeypatch.delenv("SLURM_JOB_ID", raising=False)
    options = ["--hypothesis", "H001", "--device", "cpu"]
    assert "login node" in workspace.run(PREFLIGHT, *options).stderr
    assert "login node" not in workspace.run(PREFLIGHT, *options, SLURM_JOB_ID="1").stderr


@pytest.mark.parametrize("factory", [True, False])
def test_preflight_uses_adapter_optimizer_and_reports_its_rate(workspace, factory):
    optimizer = "make_optimizer" if factory else "make_optimizer(case.model.parameters())"
    workspace.write(
        "src/models/optimizer_case.py",
        "import torch\n"
        "from src.models.cases import reference\n"
        "class TrackedAdamW(torch.optim.AdamW):\n"
        "    def step(self):\n"
        "        from pathlib import Path\n"
        "        Path('optimizer-used').touch()\n"
        "        return super().step()\n"
        "def make_optimizer(parameters):\n"
        "    return TrackedAdamW(parameters, lr=0.03)\n"
        "def build():\n"
        "    case = reference()\n"
        f"    return case._replace(optimizer={optimizer})\n",
    )
    result = workspace.run(
        PREFLIGHT,
        "--hypothesis",
        "H001",
        "--case",
        "src.models.optimizer_case:build",
        "--device",
        "cpu",
    )
    assert (workspace.root / "optimizer-used").is_file(), result.stderr
    assert workspace.report("preflight")["optimizer"] == {
        "name": "TrackedAdamW",
        "learning_rates": [0.03],
        "source": "adapter",
    }
