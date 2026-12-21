# hotdocs-criterion: sha256:ce2c1283cdbe428e0bd2bc78c4c80ccfb9ebc701b79180a7e9d936f5176b9a17
"""AC-DTASK-015: apply then unlock with a configured audit_schema.

Given a project (the duckdb project of AC-DTASK-003) with
"defaults:\n  audit_schema: ops\n" appended to dmt_project.yml,
when main(["apply", ...]) and then main(["unlock", ...]) run,
then apply returns 0, the database has tables ops.dmt_audit and
ops.dmt_deploy_lock and no dmt_audit in main, and unlock returns 0
and prints "Released 0 lock(s)".
"""

import os

import pytest

import deploy_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(root):
    project_dir = os.path.join(root, "proj")
    os.makedirs(project_dir, exist_ok=True)
    db_path = os.path.join(root, "dev.duckdb")

    project_yml = (
        "name: shop\n"
        "config-version: 1\n"
        "profile: shop\n"
    )
    # The criterion appends exactly this text to dmt_project.yml.
    project_yml = project_yml + "defaults:\n  audit_schema: ops\n"
    _write(os.path.join(project_dir, "dmt_project.yml"), project_yml)

    profiles_yml = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + repr(db_path) + "\n"
    )
    _write(os.path.join(project_dir, "profiles.yml"), profiles_yml)

    model_yml = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_name\n"
        "        type: string(100)\n"
    )
    _write(os.path.join(project_dir, "models", "customer.yml"), model_yml)
    return project_dir, db_path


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
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(str(tmp_path))

    project_dir, db_path = _build_project(str(tmp_path))

    rc_apply = deploy_task.main(["apply", "--project-dir", project_dir])
    apply_out = capsys.readouterr()
    assert rc_apply == 0, (
        "apply returned " + repr(rc_apply)
        + "\nstdout:\n" + apply_out.out + "\nstderr:\n" + apply_out.err
    )

    tables = _tables(db_path)
    assert ("ops", "dmt_audit") in tables, repr(sorted(tables))
    assert ("ops", "dmt_deploy_lock") in tables, repr(sorted(tables))
    assert ("main", "dmt_audit") not in tables, repr(sorted(tables))

    rc_unlock = deploy_task.main(["unlock", "--project-dir", project_dir])
    unlock_out = capsys.readouterr()
    assert rc_unlock == 0, (
        "unlock returned " + repr(rc_unlock)
        + "\nstdout:\n" + unlock_out.out + "\nstderr:\n" + unlock_out.err
    )
    assert "Released 0 lock(s)" in unlock_out.out, repr(unlock_out.out)