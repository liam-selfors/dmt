# hotdocs-criterion: sha256:96fee9d54aec008a436557686040fcb321f4834bb98125205d9140483d735a2f
"""AC-DOCT-001: usage and configuration errors make docs_task.main return 3."""

import pytest

import docs_task


DIR = object()  # placeholder replaced by the project directory


CASES = [
    ["docs", "generate", "--project-dir", DIR, "--target", "nope"],
    [],
    ["erd"],
    ["docs"],
    ["erd", "export", "--project-dir", DIR],
    ["erd", "export", "--project-dir", DIR, "--format", "mermaid", "-s", "colour:red"],
    ["docs", "publish"],
    ["erd", "export", "--project-dir", DIR, "--format", "png"],
    ["docs", "serve", "--project-dir", DIR, "--port", "x"],
    ["docs", "generate", "--project-dir", DIR, "--with-pl"],
    ["docs", "serve", "--project-dir", DIR, "--po", "1"],
    ["erd", "export", "--project-dir", DIR, "--form", "dot"],
    ["erd", "export", "--project-dir", DIR, "--format"],
]


def _case_id(argv):
    return " ".join("<dir>" if a is DIR else a for a in argv) or "<empty>"


@pytest.fixture
def project(tmp_path, monkeypatch):
    proj = tmp_path / "shop"
    proj.mkdir()
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (proj / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(proj / "dev.duckdb")) + "\n"
        "      schema: main\n"
    )
    (proj / "models").mkdir()
    elsewhere = tmp_path / "cwd"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    return str(proj)


@pytest.mark.parametrize("template", CASES, ids=[_case_id(c) for c in CASES])
def test_usage_and_config_errors_return_3(project, template, capsys):
    argv = [project if a is DIR else a for a in template]
    rc = docs_task.main(argv)
    captured = capsys.readouterr()
    assert rc == 3, "argv=%r stderr=%r" % (argv, captured.err)
    if "--target" in template:
        assert "nope" in captured.err