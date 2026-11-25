# hotdocs-criterion: sha256:efe0c93fe40d48b7a90b047b83ee04f77abe2040139c02107bc3dae78cbc11b7
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(tmp_path):
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir, exist_ok=True)
    db_path = str(tmp_path / "dev.duckdb")

    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n"
        "config-version: 1\n"
        "defaults:\n"
        "  audit_schema: ops\n",
    )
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
    _write(
        os.path.join(project_dir, "models", "customer.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_name\n"
        "        type: string(100)\n",
    )
    return project_dir, db_path


def test_ac_dtask_015_audit_schema_from_defaults(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir, db_path = _build_project(tmp_path)

    rc_apply = deploy_task.main(
        ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    apply_out = capsys.readouterr()
    assert rc_apply == 0, apply_out.out + apply_out.err

    rc_unlock = deploy_task.main(
        ["unlock", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    unlock_out = capsys.readouterr()
    assert rc_unlock == 0, unlock_out.out + unlock_out.err
    assert "Released 0 lock(s)" in unlock_out.out

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT lower(table_schema), lower(table_name) "
            "FROM information_schema.tables"
        ).fetchall()
    finally:
        con.close()
    tables = {(r[0], r[1]) for r in rows}

    assert ("ops", "dmt_audit") in tables, tables
    assert ("ops", "dmt_deploy_lock") in tables, tables
    assert ("main", "dmt_audit") not in tables, tables