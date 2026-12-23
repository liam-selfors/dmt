# hotdocs-criterion: sha256:11c61e61ec2def478496b503f9d2c6f2b998b83137f0d64c3f590cb14f920586
"""AC-DTASK-015: apply with defaults.audit_schema keeps the audit tables in that schema.

Covers R-DTASK-005: `dmt apply` calls deploy-executor `apply` with the
project's `audit_schema`; `dmt unlock` afterwards finds no held lock.
"""
import json

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(project_dir, db_path):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "models").mkdir(exist_ok=True)

    project_yml = (
        "name: shop\n"
        + "config-version: 1\n"
        + "profile: shop\n"
    )
    # The criterion: append the audit_schema default to dmt_project.yml.
    project_yml = project_yml + "defaults:\n  audit_schema: ops\n"
    (project_dir / "dmt_project.yml").write_text(project_yml, encoding="utf-8")

    profiles_yml = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(str(db_path)) + "\n"
        + "      schema: main\n"
        + "      threads: 1\n"
    )
    (project_dir / "profiles.yml").write_text(profiles_yml, encoding="utf-8")

    model_yml = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_name\n"
        + "        type: string(100)\n"
    )
    (project_dir / "models" / "customer.yml").write_text(model_yml, encoding="utf-8")


def _tables(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=str(db_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT table_schema, table_name FROM information_schema.tables"
        ).fetchall()
    finally:
        con.close()
    return {(str(s).lower(), str(t).lower()) for s, t in rows}


def test_ac_dtask_015_audit_schema_from_project_defaults(tmp_path, monkeypatch, capsys):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = tmp_path / "proj"
    db_path = tmp_path / "dev.duckdb"
    _write_project(project_dir, db_path)
    monkeypatch.chdir(project_dir)

    rc_apply = deploy_task.main(["apply", "--project-dir", str(project_dir)])
    applied = capsys.readouterr()
    assert rc_apply == 0, "apply returned " + repr(rc_apply) + "\nstdout:\n" + applied.out + "\nstderr:\n" + applied.err

    tables = _tables(db_path)
    assert ("ops", "dmt_audit") in tables, repr(sorted(tables))
    assert ("ops", "dmt_deploy_lock") in tables, repr(sorted(tables))
    assert ("main", "dmt_audit") not in tables, repr(sorted(tables))

    rc_unlock = deploy_task.main(["unlock", "--project-dir", str(project_dir)])
    unlocked = capsys.readouterr()
    assert rc_unlock == 0, "unlock returned " + repr(rc_unlock) + "\nstdout:\n" + unlocked.out + "\nstderr:\n" + unlocked.err
    assert "Released 0 lock(s)" in unlocked.out, unlocked.out