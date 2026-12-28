# hotdocs-criterion: sha256:dbe48a562bde7ce15e5f9eb293cf9a96d2a416c586d8d8102060f685f429c3d4
"""AC-DTASK-018: `dmt plan --detailed-exitcode` exit codes (R-DTASK-004)."""

import json
import os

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
    "      - name: missing_id\n"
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


def make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    write(str(project / "dmt_project.yml"), PROJECT_YML)
    db_path = str(tmp_path / "shop.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    write(str(project / "profiles.yml"), profiles)
    write(str(project / "models" / "customer.yml"), model_text(""))
    return str(project)


def test_plan_detailed_exitcode(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project = make_project(tmp_path)
    model_path = os.path.join(project, "models", "customer.yml")

    rc = deploy_task.main(["apply", "--project-dir", project])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    # First: nothing changed since the apply.
    rc = deploy_task.main(["plan", "--project-dir", project, "--detailed-exitcode"])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    assert "No changes." in out.out

    # Second: a nullable string column is added.
    write(model_path, model_text(NOTE_COLUMN))
    rc = deploy_task.main(["plan", "--project-dir", project, "--detailed-exitcode"])
    out = capsys.readouterr()
    assert rc == 2, out.out + out.err
    assert "Plan: " in out.out

    # Same state without --detailed-exitcode returns 0.
    rc = deploy_task.main(["plan", "--project-dir", project])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    assert "Plan: " in out.out

    # Third: instead, a column referencing a missing entity (compile error).
    write(model_path, model_text(MISSING_REF_COLUMN))
    rc = deploy_task.main(["plan", "--project-dir", project, "--detailed-exitcode"])
    out = capsys.readouterr()
    assert rc == 1, out.out + out.err