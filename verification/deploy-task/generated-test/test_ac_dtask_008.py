# hotdocs-criterion: sha256:36d7aa9b20ec36de9b51532adcb27dd0dffb932fb579cfaca26b757fa09e3971
"""AC-DTASK-008: `dmt unlock` releases a stale lock row and reports the count."""
import json

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    _write(
        project / "dmt_project.yml",
        "name: shop\n" + "config-version: 1\n" + "profile: shop\n",
    )
    db_path = str(tmp_path / "dev.duckdb")
    _write(
        project / "profiles.yml",
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n",
    )
    _write(
        project / "models" / "customer.yml",
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_name\n"
        + "        type: string(100)\n",
    )
    return project, db_path


def _lock_schema(con):
    rows = con.execute(
        "SELECT table_schema FROM information_schema.tables "
        "WHERE lower(table_name) = 'dmt_deploy_lock'"
    ).fetchall()
    assert rows, "apply did not create the dmt_deploy_lock audit table"
    return rows[0][0]


def test_unlock_releases_stale_lock(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(tmp_path)

    project, db_path = _make_project(tmp_path)
    common = ["--project-dir", str(project), "--profiles-dir", str(project)]

    # Given an applied duckdb project ...
    rc = deploy_task.main(["apply"] + common)
    assert rc == 0, capsys.readouterr()
    capsys.readouterr()

    # ... with a stale lock row for "shop/dev"
    con = duckdb.connect(database=db_path)
    try:
        schema = _lock_schema(con)
        rel = '"' + schema + '".dmt_deploy_lock'
        con.execute("DELETE FROM " + rel)
        con.execute(
            "INSERT INTO " + rel
            + " (lock_name, invocation_id, holder, acquired_at) VALUES (?, ?, ?, ?::TIMESTAMPTZ)",
            [
                "shop/dev",
                "00000000-0000-0000-0000-000000000001",
                "someone@elsewhere",
                "2020-01-01 00:00:00+00",
            ],
        )
        count = con.execute("SELECT COUNT(*) FROM " + rel).fetchone()[0]
        assert count == 1
    finally:
        con.close()

    # When main(["unlock", "--project-dir", dir]) runs
    rc = deploy_task.main(["unlock"] + common)
    out = capsys.readouterr()

    # Then it returns 0 and prints "Released 1 lock(s)"
    assert rc == 0, out
    assert "Released 1 lock(s)" in out.out

    con = duckdb.connect(database=db_path)
    try:
        remaining = con.execute(
            "SELECT COUNT(*) FROM \"" + schema + "\".dmt_deploy_lock WHERE lock_name = ?",
            ["shop/dev"],
        ).fetchone()[0]
    finally:
        con.close()
    assert remaining == 0