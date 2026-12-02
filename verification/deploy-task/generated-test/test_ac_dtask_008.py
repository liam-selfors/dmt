# hotdocs-criterion: sha256:f8c71eb5fae6cb1b2796aa11483019f384f29f75cb3534404f21d9be6e0cb6b1
import json
import os

import pytest

import deploy_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root):
    project_dir = os.path.join(root, "proj")
    db_path = os.path.join(root, "dev.duckdb")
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
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string(200)\n",
    )
    return project_dir, db_path


def test_unlock_releases_stale_lock_and_reports_count(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project_dir, db_path = _make_project(str(tmp_path))

    # Given an applied duckdb project ...
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    capsys.readouterr()
    assert rc == 0

    # ... with a stale lock row for "shop/dev"
    con = duckdb.connect(database=db_path)
    try:
        rows = con.execute(
            "SELECT table_schema FROM information_schema.tables "
            "WHERE lower(table_name) = 'dmt_deploy_lock'"
        ).fetchall()
        assert rows, "the applied project has no dmt_deploy_lock audit table"
        audit_schema = rows[0][0]
        con.execute(
            'INSERT INTO "' + audit_schema + '".dmt_deploy_lock '
            "(lock_name, invocation_id, holder, acquired_at) "
            "VALUES (?, ?, ?, CAST(? AS TIMESTAMPTZ))",
            [
                "shop/dev",
                "00000000-0000-0000-0000-000000000001",
                "someone@elsewhere",
                "2020-01-01 00:00:00+00",
            ],
        )
        count = con.execute(
            'SELECT COUNT(*) FROM "' + audit_schema + '".dmt_deploy_lock '
            "WHERE lock_name = 'shop/dev'"
        ).fetchall()[0][0]
        assert count == 1
    finally:
        con.close()

    # When main(["unlock", "--project-dir", dir]) runs
    rc = deploy_task.main(["unlock", "--project-dir", project_dir])
    out = capsys.readouterr().out

    # Then it returns 0 and prints "Released 1 lock(s)"
    assert rc == 0
    assert "Released 1 lock(s)" in out