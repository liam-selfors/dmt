# hotdocs-criterion: sha256:2e885139f7a24f9dc2f81dc72d44271f277099cb472e5c3ba6537105d1a5c545
import os

import pytest

import compile_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)

MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    description: Customers of the shop\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_name\n"
    "        type: string\n"
)


def _make_project(root):
    project = root / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "profiles.yml").write_text(PROFILES_YML)
    (project / "models" / "customer.yml").write_text(MODEL_YML)
    return str(project)


@pytest.fixture
def project_dir(tmp_path, monkeypatch):
    for name in ("DMT_PROFILES_DIR", "DMT_TARGET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    d = _make_project(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    return d


def _run(argv, capsys):
    capsys.readouterr()
    rc = compile_task.main(list(argv))
    out, err = capsys.readouterr()
    return rc, out, err


def test_compile_argument_parsing(project_dir, capsys):
    d = project_dir

    rc, out, err = _run(["compile", "--project-dir", d], capsys)
    assert rc == 0, err

    rc, out, err = _run(["compile", "--project-dir=" + d], capsys)
    assert rc == 0, err

    usage_errors = [
        ["compile", "--project-dir"],
        ["compile", "--bogus"],
        ["frobnicate"],
        [],
        ["compile", "--vars", "[1"],
    ]
    for argv in usage_errors:
        rc, out, err = _run(argv, capsys)
        assert rc == 3, (argv, rc)
        assert err.strip() != "", argv

    rc, out, err = _run(["compile", "-h"], capsys)
    assert rc == 0
    assert "usage" in out.lower()


def test_prefixes_and_foreign_flags_are_rejected(project_dir, capsys):
    d = project_dir

    cases = [["--he"]]
    for verb in ("parse", "compile", "ls", "lint", "deps", "clean", "schema"):
        cases.append([verb, "--he"])
    cases.append(["ls", "--project-dir", d, "--outp", "id"])
    cases.append(["lint", "--project-dir", d, "--state", d])

    for argv in cases:
        rc, out, err = _run(argv, capsys)
        assert rc == 3, (argv, rc)
        assert err.strip() != "", argv