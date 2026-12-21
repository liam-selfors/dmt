# hotdocs-criterion: sha256:4dfc90cd7e5bc83b4594d0db23d39885f9901806725544696eebcd178810cd5c
import os

import pytest

import deploy_task


BASE_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "      - name: name\n"
    "        type: string\n"
)

NOTE_MODEL = BASE_MODEL + (
    "      - name: note\n"
    "        type: string\n"
    "        nullable: true\n"
)

MISSING_REF_MODEL = BASE_MODEL + (
    "      - name: missing_id\n"
    "        type: bigint\n"
    "        references: ref('missing_entity')\n"
)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "models").mkdir()
    _write(str(project / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    db_path = str(tmp_path / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    _write(str(project / "profiles.yml"), profiles)
    _write(str(project / "models" / "customer.yml"), BASE_MODEL)
    return project


def _run(capsys, argv):
    capsys.readouterr()
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def test_ac_dtask_018_plan_detailed_exitcode(tmp_path, monkeypatch, capsys):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _make_project(tmp_path)
    monkeypatch.chdir(str(project))
    d = str(project)
    model_path = str(project / "models" / "customer.yml")

    code, out = _run(capsys, ["apply", "--project-dir", d])
    assert code == 0, out

    # First: no changes after apply.
    code, out = _run(capsys, ["plan", "--project-dir", d, "--detailed-exitcode"])
    assert code == 0, out
    assert "No changes." in out

    # Second: a nullable column note is added.
    _write(model_path, NOTE_MODEL)
    code, out = _run(capsys, ["plan", "--project-dir", d, "--detailed-exitcode"])
    assert code == 2, out
    assert "Plan: " in out

    # Without --detailed-exitcode on the second state: 0.
    code, out = _run(capsys, ["plan", "--project-dir", d])
    assert code == 0, out

    # Third: a column referencing a missing entity is added instead.
    _write(model_path, MISSING_REF_MODEL)
    code, out = _run(capsys, ["plan", "--project-dir", d, "--detailed-exitcode"])
    assert code == 1, out