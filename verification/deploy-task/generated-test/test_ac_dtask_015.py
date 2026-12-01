# hotdocs-criterion: sha256:cf585646e4c11b5841fa17c81799b7a0819d00b75b527dc9410319b4d16489eb
import os

import pytest

import deploy_task


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    db_path = str(tmp_path / "dev.duckdb")
    _write(
        project / "dmt_project.yml",
        "name: shop\n"
        "config-version: 1\n"
        "defaults:\n  audit_schema: ops\n",
    )
    _write(
        project / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: '" + db_path.replace("'", "''") + "'\n"
        "      schema: main\n",
    )
    _write(
        project / "models" / "customer.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: name\n"
        "        type: string(100)\n",
    )
    return project, db_path


def _tables(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT table_schema, table_name FROM information_schema.tables"
        ).fetchall()
    finally:
        con.close()
    return {(str(s).lower(), str(t).lower()) for s, t in rows}


def test_ac_dtask_015_audit_schema_from_project_defaults(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)
    project, db_path = _make_project(tmp_path)
    project_dir = str(project)

    rc_apply = deploy_task.main(["apply", "--project-dir", project_dir])
    apply_out = capsys.readouterr()
    assert rc_apply == 0, apply_out.out + apply_out.err

    tables = _tables(db_path)
    assert ("ops", "dmt_audit") in tables, sorted(tables)
    assert ("ops", "dmt_deploy_lock") in tables, sorted(tables)
    assert ("main", "dmt_audit") not in tables, sorted(tables)

    rc_unlock = deploy_task.main(["unlock", "--project-dir", project_dir])
    unlock_out = capsys.readouterr()
    assert rc_unlock == 0, unlock_out.out + unlock_out.err
    assert "Released 0 lock(s)" in unlock_out.out