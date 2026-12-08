# hotdocs-criterion: sha256:4e00b016154a70a6a90cd30f89e272a36247f65105c4052111cbd9a5ebae274f
import duckdb

import deploy_task


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    db_path = str(tmp_path / "dev.duckdb")
    _write(
        project / "dmt_project.yml",
        "name: shop\n" + "config-version: 1\n" + "profile: shop\n",
    )
    _write(
        project / "profiles.yml",
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
    )
    _write(
        project / "models" / "orders.yml",
        "version: 1\n"
        + "entities:\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "      - name: amount\n"
        + "        type: integer\n",
    )
    return project, db_path


def _insert_stale_lock(db_path):
    con = duckdb.connect(database=db_path)
    try:
        rows = con.execute(
            "SELECT table_schema FROM information_schema.tables "
            "WHERE lower(table_name) = 'dmt_deploy_lock'"
        ).fetchall()
        assert len(rows) == 1, "expected exactly one dmt_deploy_lock table after apply, found " + repr(rows)
        schema = rows[0][0]
        rel = '"' + schema.replace('"', '""') + '".dmt_deploy_lock'
        existing = con.execute(
            "SELECT COUNT(*) FROM " + rel + " WHERE lock_name = ?", ["shop/dev"]
        ).fetchall()[0][0]
        assert existing == 0, "apply left a lock row behind"
        con.execute(
            "INSERT INTO " + rel + " (lock_name, invocation_id, holder, acquired_at) "
            "VALUES (?, ?, ?, CAST('2020-01-01 00:00:00+00' AS TIMESTAMPTZ))",
            ["shop/dev", "00000000-0000-0000-0000-000000000001", "someone@somehost"],
        )
        count = con.execute(
            "SELECT COUNT(*) FROM " + rel + " WHERE lock_name = ?", ["shop/dev"]
        ).fetchall()[0][0]
        assert count == 1
    finally:
        con.close()


def test_ac_dtask_008_unlock_releases_stale_lock(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project, db_path = _make_project(tmp_path)
    project_dir = str(project)

    # Given an applied duckdb project
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    captured = capsys.readouterr()
    assert rc == 0, "apply failed: " + repr(captured.out) + " " + repr(captured.err)

    # ... with a stale lock row for "shop/dev"
    _insert_stale_lock(db_path)

    # When
    rc = deploy_task.main(["unlock", "--project-dir", project_dir])
    captured = capsys.readouterr()

    # Then
    assert rc == 0, "unlock returned " + repr(rc) + ": " + repr(captured.out) + " " + repr(captured.err)
    assert "Released 1 lock(s)" in captured.out, repr(captured.out)