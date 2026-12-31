import json

from .helpers import LOG, document, logged, opened


def test_exploration_keeps_failed_tries_and_confirmation_uses_fresh_seeds(workspace):
    search = ["explore", "--batch", "initial", "--split", "train-holdout"]
    killed = ["--config", "wide", "--seed", 3, "--seconds", 5, "--outcome", "killed"]
    completed = ["--config", "wide+decay", "--seed", 4, "--seconds", 7, "--metric", 1.7]
    assert "--kind" in workspace.run(LOG, *search, *killed).stderr
    assert (
        "1 configs, 1 runs" in workspace.run(LOG, *search, *killed, "--kind", "architecture").stdout
    )
    kinds = ["speed", "optimizer", "regularization", "data"]
    flags = [flag for kind in kinds for flag in ("--kind", kind)]
    result = workspace.run(LOG, *search, *completed, *flags)
    assert (
        "2 configs, 2 runs" in result.stdout
        and "Required kinds not tried yet: none\n" in result.stdout
    )
    log = workspace.root / "docs/hypotheses/explore-initial.jsonl"
    records = [json.loads(line) for line in log.read_text().splitlines()]
    assert records[0] == {
        "config": "wide",
        "split": "train-holdout",
        "seed": 3,
        "seconds": 5,
        "outcome": "killed",
        "metric": None,
        "kinds": ["architecture"],
    }
    assert records[1]["metric"] == 1.7 and records[1]["kinds"] == kinds
    assert opened(workspace, "--exploration", "initial:1").returncode == 1
    selection = ["--exploration", "initial:2", "--confirm-split", "validation"]
    for seed in (6, 7):
        rerun = [*completed, "--seed", seed]
        assert workspace.run(LOG, *search, *rerun, *flags).returncode == 0
    assert opened(workspace, *selection).returncode == 0
    assert "best of 2 configs, 4 runs" in document(workspace).read_text()
    assert "not used in exploration" in logged(workspace, 1.8, seed=4).stderr
    assert logged(workspace, 1.8, seed=5).returncode == 0
    assert "already has" in logged(workspace, 1.8, seed=5).stderr


def test_untried_kinds_need_a_reason_that_freezes_with_the_plan(workspace):
    workspace.run(
        LOG,
        "explore",
        "--batch",
        "quick",
        "--config",
        "cache",
        "--split",
        "train-holdout",
        "--kind",
        "speed",
        "--seed",
        4,
        "--seconds",
        7,
        "--metric",
        1.7,
    )
    selection = ["--exploration", "quick:1", "--confirm-split", "validation"]
    missing = "Untried kinds: optimizer, regularization, data, architecture."
    assert missing in opened(workspace, *selection).stderr
    assert missing in opened(workspace, *selection, "--untried", " ").stderr
    assert opened(workspace, *selection, "--untried", "Time ran out").returncode == 0
    file = document(workspace)
    assert missing + " Time ran out" in file.read_text()
    assert logged(workspace, 1.8).returncode == 0
    file.write_text(file.read_text().replace("Time ran out", "No GPU"))
    assert "plan changed" in logged(workspace, 1.8, seed=1).stderr


def test_legacy_exploration_can_be_selected_with_unknown_kinds(workspace):
    record = {"config": "old", "seed": 4, "seconds": 7, "outcome": "ok", "metric": 1.7}
    workspace.write("docs/hypotheses/explore-old.jsonl", json.dumps(record) + "\n")
    result = opened(
        workspace,
        "--exploration",
        "old:1",
        "--confirm-split",
        "validation",
        "--untried",
        "Older results used one seed",
    )
    assert result.returncode == 0 and "Kinds were not recorded" in result.stdout
    assert "kinds were not recorded" in document(workspace).read_text()
    assert "Sample overlap is unknown" in result.stdout


def test_exploration_ceiling_counts_configs_and_ignores_legacy_minutes(workspace):
    intent = workspace.root / "intent/intent.toml"
    intent.write_text(intent.read_text() + "\n[exploration]\ntries = 1\nminutes = 1\n")
    flags = [
        "explore",
        "--batch",
        "initial",
        "--split",
        "train-fold",
        "--kind",
        "architecture",
        "--seconds",
        1801,
        "--metric",
        1.7,
    ]
    assert not workspace.run(LOG, *flags, "--config", "wide", "--seed", 1).stderr
    rescore = workspace.run(LOG, *flags, "--config", "wide", "--seed", 2)
    assert "1 configs, 2 runs" in rescore.stdout and not rescore.stderr
    overrun = workspace.run(LOG, *flags, "--config", "deep", "--seed", 3)
    assert overrun.returncode != 0
    assert "2 configs, 3 runs" in overrun.stdout
    assert "2 configs recorded, ceiling 1" in overrun.stderr


def test_ceiling_requires_a_recorded_reason_and_zero_disables_it(workspace):
    intent = workspace.root / "intent/intent.toml"
    original = intent.read_text()
    intent.write_text(original + "\n[exploration]\ntries = 1\n")
    flags = [
        "explore",
        "--batch",
        "limit",
        "--split",
        "train",
        "--seconds",
        1,
        "--metric",
        2,
        "--kind",
        "other",
    ]
    for seed in (1, 2, 3):
        assert (
            workspace.run(
                LOG,
                *flags,
                "--config",
                "wide",
                "--seed",
                seed,
                "--kind",
                "optimizer",
                "--kind",
                "regularization",
                "--kind",
                "data",
                "--kind",
                "architecture",
                "--kind",
                "speed",
            ).returncode
            == 0
        )
    assert workspace.run(LOG, *flags, "--config", "deep", "--seed", 1).returncode != 0
    selection = ["--exploration", "limit:1", "--confirm-split", "validation"]
    assert "ceiling 1" in opened(workspace, *selection).stderr
    assert opened(workspace, *selection, "--untried", "Review completed batch").returncode == 0
    assert (
        "Exploration ceiling exception: Review completed batch" in document(workspace).read_text()
    )
    intent.write_text(original + "\n[exploration]\ntries = 0\n")
    assert workspace.run(LOG, *flags, "--config", "wider", "--seed", 1).returncode == 0


def test_confirmation_split_checks_the_whole_batch(workspace):
    flags = ["explore", "--batch", "mixed", "--kind", "architecture", "--seconds", 1, "--metric", 1]
    assert "--split" in workspace.run(LOG, *flags, "--config", "a", "--seed", 1).stderr
    for config, split in (("a", "train-fold"), ("b", "validation")):
        assert (
            workspace.run(
                LOG,
                *flags,
                "--config",
                config,
                "--split",
                split,
                "--seed",
                1,
            ).returncode
            == 0
        )
    selection = ["--exploration", "mixed:1", "--untried", "Small pilot"]
    assert "--confirm-split" in opened(workspace, *selection).stderr
    selection += ["--confirm-split", "validation"]
    assert "--same-split" in opened(workspace, *selection).stderr
    assert opened(workspace, *selection, "--same-split", "Pilot only").returncode == 0
    assert "Same-split exception: Pilot only" in document(workspace).read_text()


def test_selection_requires_three_distinct_completed_scores(workspace):
    flags = ["explore", "--batch", "repeats", "--config", "wide", "--seconds", 1, "--metric", 1]
    for kind in ("speed", "optimizer", "regularization", "data", "architecture"):
        assert (
            workspace.run(
                LOG,
                *flags,
                "--kind",
                kind,
                "--split",
                "fold-a",
                "--seed",
                1,
            ).returncode
            == 0
        )
    selection = ["--exploration", "repeats:1", "--confirm-split", "validation"]
    assert "Re-score" in opened(workspace, *selection).stderr
    for split, seed in (("fold-b", 1), ("fold-b", 2)):
        assert (
            workspace.run(
                LOG,
                *flags,
                "--kind",
                "architecture",
                "--split",
                split,
                "--seed",
                seed,
            ).returncode
            == 0
        )
    assert opened(workspace, *selection).returncode == 0


def test_no_time_limit_needs_no_budget_share_or_speed_try(workspace):
    intent = workspace.root / "intent/intent.toml"
    intent.write_text(intent.read_text().replace("run_seconds = 60\n", ""))
    flags = ["explore", "--batch", "free", "--config", "wide", "--split", "train-fold"]
    for seed in range(3):
        completed = workspace.run(
            LOG,
            *flags,
            "--seconds",
            1,
            "--metric",
            1,
            "--seed",
            seed,
            "--kind",
            "optimizer",
            "--kind",
            "regularization",
            "--kind",
            "data",
            "--kind",
            "architecture",
        )
        assert (
            completed.returncode == 0 and "Required kinds not tried yet: none" in completed.stdout
        )
    assert (
        opened(
            workspace,
            "--exploration",
            "free:1",
            "--confirm-split",
            "validation",
            "--baseline-seconds",
            1,
        ).returncode
        == 0
    )
    text = document(workspace).read_text()
    assert "budget_share" not in text and "% of budget" not in text
    assert '"seconds": 1.0' in text and '"budget_seconds": 0' in text
