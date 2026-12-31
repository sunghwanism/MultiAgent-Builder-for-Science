import os
import subprocess
import sys
from pathlib import Path

import pytest

CHECK = "rules/privacy.py"
AT = "@"
LEAKS = {
    "e-mail address": f"write to jane.doe{AT}lab.org",
    "home folder path": "/" + "Users/jane/data",
    "secret": "sk-" + "a" * 20,
}


def commit(workspace, email):
    identity = ["-c", "user.name=t", "-c", f"user.email={email}"]
    subprocess.run(["git", "add", "-A"], cwd=workspace.root, check=True)
    subprocess.run(["git", *identity, "commit", "-qm", "x"], cwd=workspace.root, check=True)


@pytest.mark.parametrize("kind", LEAKS)
def test_leak_is_found_without_being_printed(workspace, kind):
    workspace.write("notes.md", f"ok\n{LEAKS[kind]}\n")
    done = workspace.run(CHECK)
    assert done.returncode == 1 and f"notes.md:2: {kind}" in done.stdout
    assert LEAKS[kind] not in done.stdout


def test_template_itself_is_clean(workspace):
    done = workspace.run(CHECK)
    assert done.stdout == "privacy: clean\n"


def test_leak_deleted_later_is_still_in_history(workspace):
    file = workspace.write("notes.md", LEAKS["secret"])
    commit(workspace, "t@example.com")
    file.unlink()
    commit(workspace, "t@example.com")
    assert "notes.md: secret" in workspace.run(CHECK).stdout


def test_private_author_address_is_found(workspace):
    commit(workspace, f"jane{AT}lab.org")
    assert "author or committer e-mail address" in workspace.run(CHECK).stdout


def test_conversation_records_stay_out_of_git(workspace):
    (workspace.root / ".gitignore").write_text("")
    workspace.write("docs/custom/late-work.md", "x\n")
    assert "docs/custom/late-work.md: private record" in workspace.run(CHECK).stdout


def git(workspace, *args):
    return subprocess.run(
        ["git", *args], cwd=workspace.root, capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.mark.parametrize("kind", ["non-ascii", "rename", "binary"])
def test_private_paths_in_history_without_patch_headers(workspace, kind):
    name = {"non-ascii": "notes-é.md", "rename": "renamed.md", "binary": "data.bin"}[kind]
    path = workspace.write(f"docs/themes/{name}", "synthetic\n")
    if kind == "rename":
        public = workspace.root / "public.md"
        path.rename(public)
        commit(workspace, "t@example.com")
        git(workspace, "mv", "public.md", str(path.relative_to(workspace.root)))
    elif kind == "binary":
        path.write_bytes(b"\x00\x01\x02")
    git(workspace, "add", "-f", "--", str(path.relative_to(workspace.root)))
    commit(workspace, "t@example.com")
    path.unlink()
    commit(workspace, "t@example.com")
    assert f"docs/themes/{name}: private record" in workspace.run(CHECK).stdout


@pytest.mark.parametrize(
    ("label", "separator", "value"),
    [
        ('"password"', ": ", '"example-fake-credential"'),
        ("token", ": ", "example-fake-credential"),
        ("PASSWORD", " = ", '"example-fake-credential"'),
        ("api_key", "=", "example-fake-credential"),
        ("Bearer", " ", "fake.token.value123"),
        ("github_" + "pat_", "", "f" * 30),
        ("AI" + "za", "", "f" * 35),
        ("sk_" + "live_", "", "f" * 24),
        (
            "-----BEGIN PGP",
            " ",
            "PRIVATE KEY BLOCK-----\nfake-key-data\n-----END PGP PRIVATE KEY BLOCK-----",
        ),
    ],
)
def test_credentials_are_reported_and_masked(workspace, label, separator, value):
    text = label + separator + value
    file = workspace.write("notes.txt", text)
    checked = workspace.run(CHECK)
    assert "notes.txt:1: secret" in checked.stdout
    masked = mask_file(workspace, file)
    assert "[secret]" in masked and value not in masked


def mask_file(workspace, file):
    workspace.write(
        "render.py",
        "from pathlib import Path\nfrom sys import argv\nfrom kit.transcripts import mask\n"
        "print(mask(Path(argv[1]).read_text()), end='')\n",
    )
    return workspace.run("render.py", file).stdout


@pytest.mark.parametrize(
    ("label", "separator", "value"),
    [
        ("api_key", "=", "${NAME}"),
        ('"password"', ": ", '"${NAME}"'),
        ("token", "=", "<FILL: provide the value>"),
        ("PASSWORD", " = ", "os.environ['SECRET_NAME']"),
        ("token", " = ", "tokenizer.next_token"),
        ("token", " = ", "previous_token"),
        ("secret", ": ", "load_secret_value"),
    ],
)
def test_credential_placeholders_and_expressions_stay_clean(workspace, label, separator, value):
    text = label + separator + value
    file = workspace.write("notes.txt", text)
    assert workspace.run(CHECK).stdout == "privacy: clean\n"
    assert mask_file(workspace, file) == text


def test_private_filenames_and_record_exceptions(workspace):
    bad = ["docs/changes/experiment.md", "keys/my.cert.pem", "cfg/.env-local"]
    for path in [*bad, "docs/changes/.gitkeep", "docs/themes/_template.md", "cfg/.env.example"]:
        workspace.write(path, "public test content\n")
        git(workspace, "add", "-f", "--", path)
    result = workspace.run(CHECK)
    assert result.returncode == 1
    assert {line.split(":", 1)[0] for line in result.stdout.splitlines()} == set(bad)


@pytest.mark.parametrize(
    "parts",
    [
        ("C:" + chr(92) * 2, "Users", chr(92) * 2),
        ("C:" + "/", "Users", "/"),
        ("c:" + chr(92), "Users", chr(92)),
    ],
)
def test_windows_home_spellings_are_reported(workspace, parts):
    drive, folder, separator = parts
    workspace.write("notes.txt", drive + folder + separator + "synthetic")
    assert "notes.txt:1: home folder path" in workspace.run(CHECK).stdout


def test_pre_push_scans_only_selected_refs(workspace):
    root = Path(__file__).resolve().parents[2]
    hook = workspace.write("pre-push", (root / ".githooks/pre-push").read_text())
    runner = workspace.write("fake_bin/uv", '#!/bin/sh\nshift 3\nexec "$TEST_PYTHON" "$@"\n')
    runner.chmod(0o755)
    git(workspace, "symbolic-ref", "HEAD", "refs/heads/baseline")
    commit(workspace, "t@example.com")
    clean = git(workspace, "rev-parse", "HEAD")
    git(workspace, "switch", "-qc", "private-side")
    file = workspace.write("forgotten.txt", LEAKS["secret"])
    commit(workspace, "t@example.com")
    file.unlink()
    commit(workspace, "t@example.com")
    private = git(workspace, "rev-parse", "HEAD")

    def push(ref, oid, remote_oid):
        return subprocess.run(
            ["sh", str(hook), "origin", "unused"],
            cwd=workspace.root,
            input=f"refs/heads/{ref} {oid} refs/heads/{ref} {remote_oid}\n",
            env=os.environ
            | {
                "PATH": f"{workspace.bin}{os.pathsep}{os.environ['PATH']}",
                "TEST_PYTHON": sys.executable,
            },
            capture_output=True,
            text=True,
            check=False,
        )

    assert workspace.run(CHECK).returncode == 1
    assert push("baseline", clean, "0" * len(clean)).stdout == "privacy: clean\n"
    assert push("private-side", "0" * len(clean), private).stdout == "privacy: clean\n"
    git(workspace, "switch", "-q", "baseline")
    assert workspace.run(CHECK).stdout == "privacy: clean\n"
    rejected = push("private-side", private, clean)
    assert rejected.returncode == 1 and "forgotten.txt: secret" in rejected.stdout


@pytest.mark.parametrize("name", ["DB_PASSWORD", "OPENAI_API_KEY", "hf_token"])
def test_prefixed_names_count_as_credentials(workspace, name):
    workspace.write("notes.txt", name + "=" + "correcthorse")
    assert "notes.txt:1: secret" in workspace.run(CHECK).stdout


def test_new_branch_is_not_blamed_for_what_the_remote_already_has(workspace):
    workspace.write("old.txt", LEAKS["secret"])
    commit(workspace, "t@example.com")
    git(workspace, "update-ref", "refs/remotes/origin/main", "HEAD")
    (workspace.root / "old.txt").unlink()
    commit(workspace, "t@example.com")
    tip = git(workspace, "rev-parse", "HEAD")
    line = f"refs/heads/new {tip} refs/heads/new {'0' * len(tip)}\n"

    def push(remote):
        return subprocess.run(
            [sys.executable, CHECK, "--pre-push", remote],
            cwd=workspace.root,
            input=line,
            capture_output=True,
            text=True,
            check=False,
        ).stdout

    assert push("origin") == "privacy: clean\n"
    assert "old.txt: secret" in push("public-copy")
