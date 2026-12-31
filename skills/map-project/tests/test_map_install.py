import shutil


def test_installed_agent_guide_points_to_cli(workspace, tmp_path_factory):
    target = tmp_path_factory.mktemp("map-install")
    builder = target / "builder"
    shutil.copytree(workspace.root, builder, symlinks=True)
    settings = builder / "project.toml"
    settings.write_text(settings.read_text().replace('root = "."', 'root = ".."'))
    workspace.root = target
    workspace.write(".gitignore", "/.project-map/\n")
    install = workspace.run(
        "builder/skills/tailor-template/scripts/install.py",
        "apply",
        "--keep",
        "map-project",
        "add-part",
    )
    assert install.returncode == 0, install.stderr
    instructions = (target / "AGENTS.md").read_text()
    assert "`docs/code-guide.md`" in instructions
    assert 'uv run --project "builder" python "builder/skills/map-project/' in instructions
    assert (target / ".gitignore").read_text().splitlines().count("/.project-map/") == 1
    assert all(name not in instructions for name in ("run-team", "compact-docs", "setup-project"))
    assert not (target / ".claude/skills/setup-project").exists()
    assert not (target / ".claude/skills/tailor-template").exists()
    add_part = (target / ".claude/skills/add-part/SKILL.md").read_text()
    assert "builder/skills/tailor-template/scripts/install.py" in add_part
    skipped = (target / ".graphifyignore").read_text()
    assert "/.agents/" in skipped and "/docs/code-guide.md" in skipped
