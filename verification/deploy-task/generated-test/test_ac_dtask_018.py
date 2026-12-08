# hotdocs-criterion: sha256:b26d223583838e2f3acfaf5489863bf0d2e7472914cadf50ec5b663ac649325f
import json
import os

import pytest

import deploy_task


DMT_PROJECT = "name: shop\nconfig-version: 1\n"


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _profiles(db_path):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )


BASE_COLUMNS = (
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "      - name: name\n"
    "        type: string\n"
)


def _model(extra_columns=""):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        + BASE_COLUMNS
        + extra_columns
    )


NOTE_COLUMN = (
    "      - name: note\n"
    "        type: string\n"
    "        nullable: true\n"
)

MISSING_REF_COLUMN = (
    "      - name: missing_id\n"
    "        type: bigint\n"
    "        references: " + json.dumps("ref('missing_entity')") + "\n"
)


def test_ac_dtask_018_plan_detailed_exitcode(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project = tmp_path / "shop"
    project.mkdir()
    d = str(project)
    db_path = str(project / "dev.duckdb")
    model_path = os.path.join(d, "models", "customer.yml")

    _write(os.path.join(d, "dmt_project.yml"), DMT_PROJECT)
    _write(os.path.join(d, "profiles.yml"), _profiles(db_path))
    _write(model_path, _model())

    monkeypatch.chdir(d)

    # Given: the project applied once
    rc = deploy_task.main(["apply", "--project-dir", d])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    # First: no changes
    rc1 = deploy_task.main(["plan", "--project-dir", d, "--detailed-exitcode"])
    out1 = capsys.readouterr()
    assert rc1 == 0, out1.out + out1.err
    assert "No changes." in out1.out

    # Second: nullable string column note added
    _write(model_path, _model(NOTE_COLUMN))
    rc2 = deploy_task.main(["plan", "--project-dir", d, "--detailed-exitcode"])
    out2 = capsys.readouterr()
    assert rc2 == 2, out2.out + out2.err
    assert "Plan: " in out2.out

    # And: plain plan on the second state returns 0
    rc2b = deploy_task.main(["plan", "--project-dir", d])
    out2b = capsys.readouterr()
    assert rc2b == 0, out2b.out + out2b.err

    # Third: a column referencing ref('missing_entity') instead
    _write(model_path, _model(MISSING_REF_COLUMN))
    rc3 = deploy_task.main(["plan", "--project-dir", d, "--detailed-exitcode"])
    out3 = capsys.readouterr()
    assert rc3 == 1, out3.out + out3.err