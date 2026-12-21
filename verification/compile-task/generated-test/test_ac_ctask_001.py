# hotdocs-criterion: sha256:6931feb3c075d8e45ee57e488c78ea38044b00e2fad0fe13eb9e4bbec7014f7b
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
    "  - name: orders\n"
    "    description: Customer orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: amount\n"
    "        type: decimal(12,2)\n"
)


@pytest.fixture
def project(tmp_path, monkeypatch):
    proj = tmp_path / "shop"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text(PROJECT_YML)
    (proj / "profiles.yml").write_text(PROFILES_YML)
    (proj / "models" / "orders.yml").write_text(MODEL_YML)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(proj)
    return str(proj)


def _call(argv, capsys):
    capsys.readouterr()
    rc = compile_task.main(list(argv))
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


def test_compile_flag_forms_return_zero(project, capsys):
    rc, out, err = _call(["compile", "--project-dir", project], capsys)
    assert rc == 0, err
    rc, out, err = _call(["compile", "--project-dir=" + project], capsys)
    assert rc == 0, err


@pytest.mark.parametrize(
    "argv",
    [
        ["compile", "--project-dir"],
        ["compile", "--bogus"],
        ["frobnicate"],
        [],
        ["compile", "--vars", "[1"],
    ],
)
def test_usage_errors_return_three(project, capsys, argv):
    rc, out, err = _call(argv, capsys)
    assert rc == 3
    assert err.strip() != ""


def test_compile_help_returns_zero_and_prints_usage(project, capsys):
    rc, out, err = _call(["compile", "-h"], capsys)
    assert rc == 0
    assert "usage" in out.lower()


def _abbreviation_cases(project_dir):
    cases = [["--he"]]
    for verb in ["parse", "compile", "ls", "lint", "deps", "clean", "schema"]:
        cases.append([verb, "--he"])
    cases.append(["ls", "--project-dir", project_dir, "--outp", "id"])
    cases.append(["lint", "--project-dir", project_dir, "--state", project_dir])
    return cases


def test_prefix_abbreviations_and_foreign_flags_are_usage_errors(project, capsys):
    for argv in _abbreviation_cases(project):
        rc, out, err = _call(argv, capsys)
        assert rc == 3, repr(argv)
        assert err.strip() != "", repr(argv)