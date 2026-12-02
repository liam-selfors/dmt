# hotdocs-criterion: sha256:23f35e00e0fdae892994d85ac979d45c55cbb15b173e548114d450d6e1f965f5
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


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root):
    project_dir = os.path.join(str(root), "shop")
    os.makedirs(os.path.join(project_dir, "models"))
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    model_path = os.path.join(project_dir, "models", "customer.yml")
    _write(model_path, BASE_MODEL)
    return project_dir, model_path


def test_ac_dtask_018_plan_detailed_exitcode(tmp_path, monkeypatch, capsys):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project_dir, model_path = _make_project(tmp_path)

    # Given: the project applied once
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    # First: no changes -> 0 and "No changes."
    rc = deploy_task.main(
        ["plan", "--project-dir", project_dir, "--detailed-exitcode"]
    )
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    assert "No changes." in out.out

    # Second: nullable string column note added -> 2 and "Plan: "
    _write(model_path, BASE_MODEL + NOTE_COLUMN)
    rc = deploy_task.main(
        ["plan", "--project-dir", project_dir, "--detailed-exitcode"]
    )
    out = capsys.readouterr()
    assert rc == 2, out.out + out.err
    assert "Plan: " in out.out

    # And: plan without --detailed-exitcode on the second state -> 0
    rc = deploy_task.main(["plan", "--project-dir", project_dir])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    # Third: a column referencing ref('missing_entity') instead -> 1
    _write(model_path, BASE_MODEL + MISSING_REF_COLUMN)
    rc = deploy_task.main(
        ["plan", "--project-dir", project_dir, "--detailed-exitcode"]
    )
    out = capsys.readouterr()
    assert rc == 1, out.out + out.err