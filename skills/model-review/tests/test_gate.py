import json

OVERLAP = "skills/model-review/scripts/split_overlap.py"
GATE = "skills/model-review/scripts/gate.py"
BASELINE = {"command": "train", "seconds": 60, "budget_seconds": 60, "budget_share": 1}


def write_hypothesis(workspace, baseline=None, text="", reviewed=True):
    record = f"baseline_run: {json.dumps(baseline)}\n" if baseline else ""
    review = 'reviewed_by: "Morgan"\n' if reviewed else ""
    workspace.write(
        "docs/hypotheses/H001-x.md", f'---\nstatus: "supported"\n{record}{review}---\n{text}'
    )


def test_shared_samples_are_found(workspace):
    assert workspace.run(OVERLAP, "--hypothesis", "H001").returncode == 0
    workspace.write("data/test.txt", "test-1\ntrain-2\n")
    assert workspace.run(OVERLAP, "--hypothesis", "H001").returncode == 1
    assert workspace.report("split_overlap")["overlap"]["train/test"] == 1


def test_gate_needs_every_report_for_the_current_code(workspace):
    write_hypothesis(workspace, BASELINE)
    missing = workspace.run(GATE, "H001", "--kind", "model")
    assert "FAIL preflight: no report" in missing.stdout

    workspace.run(OVERLAP, "--hypothesis", "H001")
    made = workspace.run("-c", 'from kit import report; report.save("H001", "preflight", True, {})')
    assert made.returncode == 0, made.stderr
    passing = workspace.run(GATE, "H001", "--kind", "model")
    assert passing.returncode == 0, passing.stdout

    write_hypothesis(workspace, BASELINE, "note\n")
    assert workspace.run(GATE, "H001", "--kind", "model").returncode == 0
    workspace.write("src/models/net.py", "WIDTH = 2\n")
    stale = workspace.run(GATE, "H001", "--kind", "model")
    assert stale.returncode == 1 and "code is now" in stale.stdout


def test_gate_rejects_handmade_and_edited_reports(workspace):
    write_hypothesis(workspace, BASELINE)
    message = "FAIL split_overlap: report digest missing or mismatched. Rerun its script."
    file = workspace.write("runs/reports/H001/split_overlap.json", '{"passed": true}\n')
    assert message in workspace.run(GATE, "H001", "--kind", "model").stdout
    assert workspace.run(OVERLAP, "--hypothesis", "H001").returncode == 0
    assert "pass split_overlap" in workspace.run(GATE, "H001", "--kind", "model").stdout
    file.write_text(file.read_text() + "\n")
    assert message in workspace.run(GATE, "H001", "--kind", "model").stdout


def test_gate_rejects_short_and_unrecorded_baselines(workspace):
    message = "FAIL hypothesis: headline requires a recorded full-budget baseline"
    write_hypothesis(workspace)
    missing = workspace.run(GATE, "H001", "--kind", "model")
    assert message in missing.stdout
    write_hypothesis(workspace, BASELINE | {"seconds": 30})
    short = workspace.run(GATE, "H001", "--kind", "model")
    assert message in short.stdout
    write_hypothesis(workspace, BASELINE | {"seconds": 30, "budget_seconds": 30})
    wrong_budget = workspace.run(GATE, "H001", "--kind", "model")
    assert message in wrong_budget.stdout


def test_gate_refuses_unreviewed_support(workspace):
    write_hypothesis(workspace, BASELINE, reviewed=False)
    result = workspace.run(GATE, "H001", "--kind", "model")
    assert "FAIL hypothesis: supported, not reviewed" in result.stdout
