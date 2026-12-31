QUEUE = "skills/collect-signals/scripts/signal_queue.py"


def test_queue_collects_once_and_resolves(workspace):
    for _ in range(2):
        workspace.run(QUEUE, "add", "loss is nan | step 9", "--source", "runs", "--lane", "now")
    workspace.run(QUEUE, "add", "copied layer", "--source", "builder", "--lane", "garden")
    assert workspace.run(QUEUE, "list").stdout == "Q001 [runs] loss is nan | step 9\n"
    assert workspace.run(QUEUE, "resolve", "Q001", "--by", "H001").returncode == 0
    assert workspace.run(QUEUE, "list").stdout == ""
    assert "copied layer" in workspace.run(QUEUE, "list", "--lane", "garden").stdout
    assert "not open" in workspace.run(QUEUE, "resolve", "Q001", "--by", "H001").stderr
