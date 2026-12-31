import ast
import io
import re
import tokenize
from collections.abc import Iterator
from itertools import pairwise
from typing import Any

Finding = tuple[int, str]

LINK = re.compile(r"^# https?://\S+$")
CLONE = re.compile(r"_(v\d+|final|new|old|copy|backup|tmp|fixed)(?=[_.]|$)")
DOCUMENTED = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def last_name(node: ast.AST) -> str:
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def prose(source: str, tree: ast.Module) -> Iterator[Finding]:
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT and not LINK.match(token.string):
            yield token.start[0], "comment: use a name or a type; only a bare source URL is allowed"
    for node in ast.walk(tree):
        if isinstance(node, DOCUMENTED) and ast.get_docstring(node) is not None:
            yield node.body[0].lineno, "docstring: use a name or a type"


def hidden_numbers(tree: ast.Module, names: list[str]) -> Iterator[Finding]:
    for node in ast.walk(tree):
        pairs: list[tuple[str, ast.expr | None]] = []
        if isinstance(node, FUNCTIONS):
            positional = [*node.args.posonlyargs, *node.args.args]
            defaults = node.args.defaults
            pairs += [
                (a.arg, d)
                for a, d in zip(
                    positional[len(positional) - len(defaults) :], defaults, strict=True
                )
            ]
            pairs += [
                (a.arg, d) for a, d in zip(node.args.kwonlyargs, node.args.kw_defaults, strict=True)
            ]
        elif isinstance(node, ast.Call):
            pairs += [(k.arg or "", k.value) for k in node.keywords]
        for name, value in pairs:
            if name in names and isinstance(value, ast.Constant) and value.value is not None:
                yield value.lineno, f"{name} is hardcoded: read it from the config"


def symptom_patches(tree: ast.Module, forbidden: dict[str, str]) -> Iterator[Finding]:
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and last_name(node.type or node) in (
            "",
            "Exception",
            "BaseException",
        ):
            yield node.lineno, "broad except: name the error you expect, let the rest crash"
        elif isinstance(node, ast.Call):
            name = last_name(node.func)
            if name in forbidden:
                yield node.lineno, f"{name}: {forbidden[name]}"
            loose = [k for k in node.keywords if k.arg == "strict" and is_false(k.value)]
            if name == "load_state_dict" and loose:
                yield node.lineno, "load_state_dict(strict=False) hides missing weights"
            timer = ast.unparse(node.func)
            if timer in ("time.time", "time.perf_counter"):
                yield node.lineno, "hand-made timing: use skills/cuda-opt/scripts/bench.py"


def is_false(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and node.value is False


def misplaced(path: str, tree: ast.Module, places: dict[str, list[str]]) -> Iterator[Finding]:
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for base in map(last_name, node.bases):
            allowed = places.get(base)
            if allowed and not path.startswith(tuple(f"{folder}/" for folder in allowed)):
                yield node.lineno, f"{base} subclasses live in {' or '.join(allowed)}"


def imports(tree: ast.Module) -> Iterator[tuple[int, list[str]]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from ((node.lineno, alias.name.split(".")) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = (node.module or "").split(".")
            yield from ((node.lineno, [*base, alias.name]) for alias in node.names)


def crossed_boundaries(path: str, tree: ast.Module, paths: dict[str, str]) -> Iterator[Finding]:
    evaluation, kernels = paths["eval"].split("/")[-1], paths["kernels"].split("/")[-1]
    is_evaluation = path.startswith(f"{paths['eval']}/") or path.endswith("_eval_only.py")
    for line, parts in imports(tree):
        sealed = evaluation in parts[:-1] or any(part.endswith("_eval_only") for part in parts)
        if sealed and not is_evaluation:
            yield line, "evaluation code and data stay out of training code"
        pairs = pairwise(parts)
        if any(a == kernels and b in ("cuda", "rocm") for a, b in pairs) and not path.startswith(
            f"{paths['kernels']}/"
        ):
            yield line, f"vendor kernel: import the dispatcher in {paths['kernels']}/ instead"


def empty_tests(tree: ast.Module) -> Iterator[Finding]:
    for node in ast.walk(tree):
        if isinstance(node, FUNCTIONS) and node.name.startswith("test_"):
            checks = [n for n in ast.walk(node) if isinstance(n, ast.Assert)]
            if not checks and "raises" not in {last_name(n) for n in ast.walk(node)}:
                yield node.lineno, "test checks nothing"
        elif isinstance(node, ast.Assert):
            test = node.test
            if isinstance(test, ast.Constant) or (
                isinstance(test, ast.Compare)
                and ast.dump(test.left) == ast.dump(test.comparators[0])
            ):
                yield node.lineno, "assertion can never fail"


def check_python(path: str, source: str, config: dict[str, Any], own: bool) -> list[Finding]:
    rules = config["rules"]
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return [(error.lineno or 1, f"syntax error: {error.msg}")]
    is_test = "tests" in path.split("/")
    is_tool = own and path.startswith(("skills/", "kit/", "rules/"))
    found = list(prose(source, tree)) if is_tool or (own and path == "conftest.py") else []
    if source.count("\n") > rules["max_python_lines"]:
        found.append((1, f"over {rules['max_python_lines']} lines: split by responsibility"))
    if CLONE.search(path.rsplit("/", 1)[-1]):
        found.append((1, "copied file: change the original and compare through configs"))
    if is_test:
        found += empty_tests(tree)
    elif not is_tool:
        found += hidden_numbers(tree, rules["hyperparameters"])
        found += symptom_patches(tree, rules["forbidden_calls"])
        found += misplaced(path, tree, rules["places"])
        found += crossed_boundaries(path, tree, config["paths"])
    return found
