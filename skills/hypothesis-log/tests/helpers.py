import json

LOG = "skills/hypothesis-log/scripts/hypothesis.py"
PLAN = ["--title", "Wider head", "--claim", "a wider head lowers loss because rank is the limit"]
PLAN += ["--change", "head width", "--held-fixed", "data, steps", "--refuted-if", "gain under 0.1"]


def opened(workspace, *extra):
    baseline = [
        "--baseline",
        2.0,
        "--baseline-command",
        "python train.py",
        "--baseline-seconds",
        60,
    ]
    return workspace.run(LOG, "new", *PLAN, *baseline, *extra)


def logged(workspace, value, seed=0, stage="confirm", limit_value=30, baseline=2.0):
    metrics = {"metrics": {"val_loss": value}}
    if limit_value is not None:
        metrics["metrics"]["peak"] = limit_value
    artifacts = f"runs/{stage}-{seed}"
    workspace.write(f"{artifacts}/m.json", json.dumps(metrics))
    options = [
        "--did",
        "trained 1k steps",
        "--stage",
        stage,
        "--seed",
        seed,
        "--artifacts",
        artifacts,
        "--metrics",
        f"{artifacts}/m.json",
    ]
    if stage == "confirm" and baseline is not None:
        workspace.write(f"{artifacts}/b.json", json.dumps({"metrics": {"val_loss": baseline}}))
        options += ["--baseline-metrics", f"{artifacts}/b.json"]
    return workspace.run(LOG, "run", "H001", *options)


def concluded(workspace, verdict, *extra):
    options = ["--verdict", verdict, "--result", "loss fell", "--lesson", "rank was the limit"]
    return workspace.run(LOG, "conclude", "H001", *options, *extra)


def document(workspace):
    return next(workspace.root.glob("docs/hypotheses/H001-*.md"))
