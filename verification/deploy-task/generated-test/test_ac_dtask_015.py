# hotdocs-criterion: sha256:53cd6b3b5cc5a28c84ac0c0cc8eae39ddc5c7a8b8edd7f374ed048e268b22180
"""AC-DTASK-015: apply honours defaults.audit_schema, and unlock uses it too."""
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


def _make_project(root):
    project_dir = os.path.join(root, "proj")
    os.makedirs(project_dir)
    db_path = os.path.join(root, "dev.duckdb")

    # The project of AC-DTASK-003: a minimal project "shop" on a DuckDB
    # target with one entity, plus the appended audit_schema default.
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n"
        + "config-version: 1\n"
        + "defaults:\n  audit_schema: ops\n",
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
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: name\n"
        + "        type: string(100)\n",
    )
    return project_dir, db_path


def test_ac_dtask_015_audit_schema_from_project_defaults(tmp_path, capsys, monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir, db_path = _make_project(str(tmp_path))

    apply_rc = deploy_task.main(["apply", "--project-dir", project_dir])
    apply_out = capsys.readouterr()
    assert apply_rc == 0, apply_out.out + apply_out.err

    unlock_rc = deploy_task.main(["unlock", "--project-dir", project_dir])
    unlock_out = capsys.readouterr()
    assert unlock_rc == 0, unlock_out.out + unlock_out.err
    assert "Released 0 lock(s)" in unlock_out.out

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT lower(table_schema), lower(table_name) FROM information_schema.tables"
        ).fetchall()
    finally:
        con.close()
    tables = {(s, t) for s, t in rows}

    assert ("ops", "dmt_audit") in tables, sorted(tables)
    assert ("ops", "dmt_deploy_lock") in tables, sorted(tables)
    assert ("main", "dmt_audit") not in tables, sorted(tables)