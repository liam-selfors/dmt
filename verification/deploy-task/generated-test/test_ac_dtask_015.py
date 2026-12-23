# hotdocs-criterion: sha256:ff70456d3ecd6adb3e0c8086779c514717f953e1069ae0884b0076f301f1fb99
import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(root):
    project_dir = os.path.join(root, "proj")
    os.makedirs(project_dir)
    db_path = os.path.join(project_dir, "dev.duckdb")

    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n" + "profile: shop\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n",
    )
    _write(
        os.path.join(project_dir, "models", "customer.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "      - name: name\n"
        + "        type: string\n",
    )
    # The criterion's addition to the project of AC-DTASK-003.
    with open(os.path.join(project_dir, "dmt_project.yml"), "a", encoding="utf-8") as fh:
        fh.write("defaults:\n  audit_schema: ops\n")
    return project_dir, db_path


def test_ac_dtask_015_audit_schema_from_project_defaults(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(str(tmp_path))

    project_dir, db_path = _build_project(str(tmp_path))

    rc_apply = deploy_task.main(["apply", "--project-dir", project_dir])
    apply_out = capsys.readouterr()
    assert rc_apply == 0, apply_out.out + apply_out.err

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT table_schema, table_name FROM information_schema.tables"
        ).fetchall()
    finally:
        con.close()
    tables = {(str(s).lower(), str(n).lower()) for s, n in rows}

    assert ("ops", "dmt_audit") in tables, tables
    assert ("ops", "dmt_deploy_lock") in tables, tables
    assert ("main", "dmt_audit") not in tables, tables

    rc_unlock = deploy_task.main(["unlock", "--project-dir", project_dir])
    unlock_out = capsys.readouterr()
    assert rc_unlock == 0, unlock_out.out + unlock_out.err
    assert "Released 0 lock(s)" in unlock_out.out