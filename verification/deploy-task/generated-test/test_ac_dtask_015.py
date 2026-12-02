# hotdocs-criterion: sha256:50f5b48bb6f1c5ce66988483872fc7484347a50d1d193080444d1044490a5e81
import os

import pytest

import deploy_task


duckdb = pytest.importorskip("duckdb")


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(tmp_path):
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir, exist_ok=True)
    db_path = os.path.join(project_dir, "dev.duckdb")

    project_yml = "name: shop\n" + "config-version: 1\n"
    project_yml = project_yml + "defaults:\n  audit_schema: ops\n"
    _write(os.path.join(project_dir, "dmt_project.yml"), project_yml)

    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      schema: main\n"
        + "      path: " + repr(db_path) + "\n"
    )
    _write(os.path.join(project_dir, "profiles.yml"), profiles)

    model = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: name\n"
        + "        type: string(100)\n"
    )
    _write(os.path.join(project_dir, "models", "customer.yml"), model)
    return project_dir, db_path


def _tables(db_path):
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT table_schema, table_name FROM information_schema.tables"
        ).fetchall()
    finally:
        con.close()
    return {(str(s).lower(), str(t).lower()) for s, t in rows}


def test_apply_with_audit_schema_ops_then_unlock(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir, db_path = _make_project(tmp_path)
    monkeypatch.chdir(project_dir)

    rc_apply = deploy_task.main(["apply", "--project-dir", project_dir])
    apply_out = capsys.readouterr()
    assert rc_apply == 0, apply_out.out + "\n" + apply_out.err

    tables = _tables(db_path)
    assert ("ops", "dmt_audit") in tables, tables
    assert ("ops", "dmt_deploy_lock") in tables, tables
    assert ("main", "dmt_audit") not in tables, tables

    rc_unlock = deploy_task.main(["unlock", "--project-dir", project_dir])
    unlock_out = capsys.readouterr()
    assert rc_unlock == 0, unlock_out.out + "\n" + unlock_out.err
    assert "Released 0 lock(s)" in unlock_out.out