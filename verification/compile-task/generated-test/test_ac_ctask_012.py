# hotdocs-criterion: sha256:4fd5f8dffd9fc08a0dea9152d22904a629a457b6d60bc2018f88e492ff92c655
"""AC-CTASK-012: ls/lint report a compile error on stderr only; clean on a
fresh project succeeds silently and creates no target directory."""

import os

import pytest

import compile_task


def _clear_env(monkeypatch):
    for name in ("DMT_PROFILES_DIR", "DMT_TARGET", "DMT_LOG_FORMAT"):
        monkeypatch.delenv(name, raising=False)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _minimal_project(directory):
    _write(
        os.path.join(directory, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )


def _broken_ref_project(directory):
    _minimal_project(directory)
    _write(
        os.path.join(directory, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n",
    )
    _write(
        os.path.join(directory, "models", "orders.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    description: Orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: integer\n"
        "        references: \"ref('missing_entity')\"\n",
    )


@pytest.mark.parametrize(
    "verb_args",
    [
        ["ls", "--output", "json"],
        ["lint"],
    ],
    ids=["ls-json", "lint"],
)
def test_unresolved_ref_reports_one_error_on_stderr(tmp_path, monkeypatch, capsys, verb_args):
    _clear_env(monkeypatch)
    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    _broken_ref_project(project_dir)
    monkeypatch.chdir(str(tmp_path))

    argv = [verb_args[0], "--project-dir", project_dir, "--profiles-dir", project_dir] + verb_args[1:]
    capsys.readouterr()
    rc = compile_task.main(argv)
    captured = capsys.readouterr()

    assert rc == 1, (rc, captured.out, captured.err)
    assert captured.out == ""
    assert "missing_entity" in captured.err
    assert "1 error(s)" in captured.err


def test_clean_on_fresh_project_creates_no_target(tmp_path, monkeypatch, capsys):
    _clear_env(monkeypatch)
    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    _minimal_project(project_dir)
    monkeypatch.chdir(str(tmp_path))

    assert not os.path.exists(os.path.join(project_dir, "target"))
    assert not os.path.exists(os.path.join(project_dir, "dmt_packages"))

    capsys.readouterr()
    rc = compile_task.main(["clean", "--project-dir", project_dir])
    captured = capsys.readouterr()

    assert rc == 0, (rc, captured.out, captured.err)
    assert captured.out == ""
    assert not os.path.exists(os.path.join(project_dir, "target"))