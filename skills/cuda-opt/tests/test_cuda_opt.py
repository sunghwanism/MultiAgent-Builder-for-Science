import json

FOLDER = "skills/cuda-opt/scripts"
CPU = ["--device", "cpu"]


def equivalence(workspace, candidate):
    options = [
        "--reference",
        "src.models.cases:reference",
        "--candidate",
        f"src.models.cases:{candidate}",
    ]
    devices = [*CPU, "--reference-device", "cpu", "--hypothesis", "H001"]
    return workspace.run(f"{FOLDER}/equivalence.py", *options, *devices)


def bench(workspace, label, median):
    options = ["--label", label, "--mode", "train", "--items-per-step", 4, "--steps", 20]
    done = workspace.run(f"{FOLDER}/bench.py", *options, *CPU)
    assert done.returncode == 0, done.stderr
    file = workspace.root / f"runs/bench/{label}.json"
    record = json.loads(file.read_text())
    assert record["wall_ms"]["p95"] >= record["wall_ms"]["median"] > 0
    record["wall_ms"]["median"] = median
    file.write_text(json.dumps(record))


def test_speedup_counts_only_with_equal_numbers(workspace):
    bench(workspace, "before", 10.0)
    bench(workspace, "after", 5.0)
    accept = [f"{FOLDER}/accept.py", "--hypothesis", "H001", "--change", "fused attention"]
    accept += ["--before", "before", "--after", "after"]
    assert workspace.run(*accept).returncode == 1
    assert workspace.report("speedup")["checks"]["equivalent"] is False

    assert equivalence(workspace, "skewed").returncode == 1
    assert 0.04 < workspace.report("equivalence")["outputs"]["max_relative"] < 0.06
    assert workspace.run(*accept).returncode == 1

    assert equivalence(workspace, "same_math").returncode == 0
    assert workspace.run(*accept).returncode == 0
    assert workspace.report("speedup")["speedup"] == 2.0


def test_comparing_a_case_with_itself_is_refused(workspace):
    assert "could never fail" in equivalence(workspace, "reference").stderr


def test_reference_travels_between_machines_as_a_file(workspace):
    script = f"{FOLDER}/equivalence.py"
    saved = [
        "--reference",
        "src.models.cases:reference",
        "--reference-device",
        "cpu",
        "--save",
        "ref.pt",
    ]
    assert workspace.run(script, *saved).returncode == 0
    options = [
        "--reference",
        "ref.pt",
        "--candidate",
        "src.models.cases:reference",
        "--hypothesis",
        "H001",
    ]
    done = workspace.run(script, *options, *CPU, "--seed", 7)
    assert done.returncode == 0, done.stderr


def test_profile_ranks_real_ops(workspace):
    done = workspace.run(f"{FOLDER}/summarize_profile.py", "--label", "base", *CPU)
    record = json.loads((workspace.root / "runs/profile/base.json").read_text())
    shares = [op["share"] for op in record["top"]]
    assert done.returncode == 0 and shares == sorted(shares, reverse=True)
    assert any("aten::" in op["op"] for op in record["top"])
