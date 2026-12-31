import os
import signal
import subprocess
import time

import pytest

SUBMIT = "skills/slurm-ops/scripts/submit.py"
STATUS = "skills/slurm-ops/scripts/status.py"
SBATCH = """#!/bin/sh
cat > last_script.sh
echo "$@" >> sbatch_calls
n=$(wc -l < sbatch_calls | tr -d ' ')
echo "$n"
"""
JOB = """name = "base"
command = "{command}"
smoke_command = "true"
nodes = 1
gpus_per_node = 1
cpus_per_task = 1
memory = "1G"
time = "{time}"
output_dir = "runs/logs"
required_environment = ["HOME"]
"""


@pytest.fixture
def cluster(workspace):
    workspace.write("fake_bin/sbatch", SBATCH).chmod(0o755)
    return workspace


def job(cluster, command="true", limit="01:00:00", extra=""):
    return cluster.write("configs/job.toml", JOB.format(command=command, time=limit) + extra)


def finish(cluster, number, state, log="", name="base"):
    cluster.write("fake_bin/sacct", f"#!/bin/sh\necho '{number}|{state}'\n").chmod(0o755)
    cluster.write(f"runs/logs/{name}-{number}.out", log)
    return cluster.run(STATUS).stdout


def test_full_job_waits_for_smoke_and_failures_need_a_change(cluster):
    job(cluster)
    blocked = cluster.run(SUBMIT, "configs/job.toml", "--submit")
    assert "no completed smoke job" in blocked.stdout
    assert cluster.run(SUBMIT, "configs/job.toml", "--smoke", "--submit").returncode == 0
    finish(cluster, 1, "COMPLETED", name="base-smoke")
    assert "submitted 2" in cluster.run(SUBMIT, "configs/job.toml", "--submit").stdout

    assert '"OOM"' in finish(cluster, 2, "FAILED", "torch.OutOfMemoryError: CUDA out of memory")
    again = cluster.run(SUBMIT, "configs/job.toml", "--submit")
    assert "job 2 ended in OOM" in again.stdout
    cluster.write("src/fix.py", "WIDTH = 1\n")
    assert "no completed smoke job" in cluster.run(SUBMIT, "configs/job.toml", "--submit").stdout


@pytest.mark.parametrize(
    ("state", "log", "expected"),
    [
        ("OUT_OF_MEMORY", "", "OOM"),
        ("TIMEOUT", "", "TIMEOUT"),
        ("NODE_FAIL", "", "NODE_FAIL"),
        ("CANCELLED by 12", "", "CANCELLED"),
        ("FAILED", "Watchdog caught collective operation timeout", "DIST_HANG"),
        ("FAILED", "Traceback (most recent call last):", "CODE_ERROR"),
        ("FAILED", "", "UNKNOWN"),
        ("RUNNING", "out of memory", "ACTIVE"),
    ],
)
def test_failures_are_classified(cluster, state, log, expected):
    job(cluster)
    cluster.run(SUBMIT, "configs/job.toml", "--smoke", "--submit")
    assert f'"state": "{expected}"' in finish(cluster, 1, state, log, name="base-smoke")


def test_long_jobs_must_be_resumable(cluster):
    job(cluster, limit="1-00:00:00")
    done = cluster.run(SUBMIT, "configs/job.toml")
    assert "long job without resume.checkpoint_dir" in done.stdout


def test_dry_run_submits_nothing(cluster):
    job(cluster)
    cluster.run(SUBMIT, "configs/job.toml", "--smoke")
    assert (cluster.root / "sbatch_calls").read_text() == "--test-only\n"
    assert not (cluster.root / "runs/slurm/ledger.jsonl").exists()


def test_time_limit_signal_lets_training_save_and_the_next_job_continue(cluster):
    trainer = "import os,signal,sys,time\n"
    trainer += "if os.path.exists('ckpt'):\n    open('resumed','w').close()\n    sys.exit(0)\n"
    trainer += "def save(*_):\n    time.sleep(0.5)\n    open('ckpt','w').close()\n    sys.exit(0)\n"
    trainer += "signal.signal(signal.SIGUSR1, save)\nopen('ready','w').close()\ntime.sleep(30)\n"
    cluster.write("train.py", trainer)
    resume = '\n[resume]\ncheckpoint_dir = "c"\nsignal_seconds = 60\nresume_test = "train.py"\n'
    job(cluster, command="python3 train.py", limit="1-00:00:00", extra=resume)
    cluster.run(SUBMIT, "configs/job.toml", "--smoke", "--submit")
    finish(cluster, 1, "COMPLETED", name="base-smoke")
    chained = cluster.run(SUBMIT, "configs/job.toml", "--submit", "--chain", 2)
    assert "--dependency=afterany:2" in (cluster.root / "sbatch_calls").read_text(), chained.stdout

    root = cluster.root
    first = subprocess.Popen(["bash", "last_script.sh"], cwd=root, env=dict(os.environ))
    deadline = time.monotonic() + 20
    while not (root / "ready").exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    first.send_signal(signal.SIGUSR1)
    first.wait(timeout=20)
    assert (root / "ckpt").exists()
    assert not (root / "runs/logs/base.finished").exists()
    subprocess.run(["bash", "last_script.sh"], cwd=root, check=True)
    assert (root / "resumed").exists() and (root / "runs/logs/base.finished").exists()
