# hotdocs-criterion: sha256:44335bb1df39fd50bdf2a5f8f436f7385d4e5be388a0b112455a055e2561e290
import json
import os

import pytest

import deploy_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

BASE_COLUMNS = (
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "      - name: name\n"
    "        type: string\n"
)

NOTE_COLUMN = (
    "      - name: note\n"
    "        type: string\n"
    "        nullable: true\n"
)

MISSING_REF_COLUMN = (
    "      - name: other_id\n"
    "        type: bigint\n"
    "        references: \"ref('missing_entity')\"\n"
)


def model_text(extra_columns):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        + BASE_COLUMNS
        + extra_columns
    )


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


@pytest.fixture
def project(tmp_path, monkeypatch):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    proj = tmp_path / "shop"
    proj.mkdir()
    write(str(proj / "dmt_project.yml"), PROJECT_YML)
    db_path = str(proj / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    write(str(proj / "profiles.yml"), profiles)
    write(str(proj / "models" / "customer.yml"), model_text(""))
    monkeypatch.chdir(str(proj))
    return str(proj)


def test_ac_dtask_018_detailed_exitcode(project, capsys):
    d = project
    model_path = os.path.join(d, "models", "customer.yml")

    rc = deploy_task.main(["apply", "--project-dir", d])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    # First: no changes after apply
    rc = deploy_task.main(["plan", "--project-dir", d, "--detailed-exitcode"])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    assert "No changes." in out.out

    # Second: a nullable column note is added
    write(model_path, model_text(NOTE_COLUMN))
    rc = deploy_task.main(["plan", "--project-dir", d, "--detailed-exitcode"])
    out = capsys.readouterr()
    assert rc == 2, out.out + out.err
    assert "Plan: " in out.out

    # And: plan without --detailed-exitcode on the second state returns 0
    rc = deploy_task.main(["plan", "--project-dir", d])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    # Third: instead a column referencing a missing entity
    write(model_path, model_text(MISSING_REF_COLUMN))
    rc = deploy_task.main(["plan", "--project-dir", d, "--detailed-exitcode"])
    out = capsys.readouterr()
    assert rc == 1, out.out + out.err