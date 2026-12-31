import re
import tomllib
from pathlib import Path

import pytest

TEMPLATE = Path(__file__).parents[3]
ROUTE = "skills/assign-model/scripts/route.py"
ROUTING = tomllib.loads((TEMPLATE / "skills/assign-model/routing.toml").read_text())
RATINGS = [(j, r) for j in ["routine", "scoped", "open", "frontier"] for r in ["low", "high"]]


def picked(workspace, judgment, risk, **env):
    return workspace.run(ROUTE, "pick", "--judgment", judgment, "--risk", risk, **env).stdout


def escalated(workspace, model, effort, problem):
    options = ["--model", model, "--effort", effort, "--problem", problem]
    return workspace.run(ROUTE, "escalate", *options)


def test_harder_or_riskier_work_never_gets_a_weaker_model():
    strength = {
        rating: ROUTING["models"].index(ROUTING[rating[0]][rating[1]][0]) for rating in RATINGS
    }
    for judgment, _ in RATINGS:
        assert strength[judgment, "low"] <= strength[judgment, "high"]
    for risk in ["low", "high"]:
        ordered = [strength[rating] for rating in RATINGS if rating[1] == risk]
        assert ordered == sorted(ordered)


def test_expensive_choices_ask_and_overrides_are_visible(workspace):
    assert picked(workspace, "routine", "low") == "model=haiku effort=low\n"
    assert "ask the human" in picked(workspace, "frontier", "high")
    forced = picked(workspace, "routine", "low", CLAUDE_CODE_EFFORT_LEVEL="max")
    assert "CLAUDE_CODE_EFFORT_LEVEL=max is set and wins" in forced


@pytest.mark.parametrize(
    ("model", "effort", "problem", "expected"),
    [
        ("sonnet", "medium", "shallow", "model=sonnet effort=high"),
        ("sonnet", "medium", "wrong", "model=opus effort=medium"),
        ("fable", "high", "wrong", "model=fable effort=xhigh"),
        ("opus", "max", "shallow", "model=fable effort=max"),
    ],
)
def test_escalation_follows_the_reason(workspace, model, effort, problem, expected):
    assert escalated(workspace, model, effort, problem).stdout.startswith(expected)


def test_escalation_ends_by_asking(workspace):
    done = escalated(workspace, "fable", "max", "wrong")
    assert done.returncode == 1 and "split the task" in done.stdout


def test_review_learns_from_records_of_the_current_setting(workspace):
    def log(judgment, model, effort, outcome):
        options = ["--agent", "x", "--judgment", judgment, "--risk", "low", "--model", model]
        workspace.run(ROUTE, "log", *options, "--effort", effort, "--outcome", outcome)

    for _ in range(5):
        log("routine", "haiku", "low", "pass")
        log("scoped", "sonnet", "medium", "fail")
    log("open", "sonnet", "low", "fail")
    rows = workspace.run(ROUTE, "review").stdout.splitlines()
    assert "routine/low haiku low: 5/5 passed, always passes: try one step cheaper" in rows
    assert "scoped/low sonnet medium: 0/5 passed, fails often: go one step up" in rows
    assert "open/low opus medium: 0/0 passed, too few records" in rows


def test_agent_defaults_use_known_settings_that_need_no_approval():
    for file in (TEMPLATE / ".claude/agents").glob("*.md"):
        head = file.read_text().split("---")[1]
        model = re.search(r"^model: (\w+)$", head, re.MULTILINE)[1]
        effort = re.search(r"^effort: (\w+)$", head, re.MULTILINE)[1]
        assert model in ROUTING["models"] and effort in ROUTING["efforts"], file.name
        assert not {model, effort} & set(ROUTING["ask_first"]), file.name
