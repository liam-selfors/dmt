# hotdocs-criterion: sha256:b6283e75e568a9664ccf773660f5a15dc268d6ce40a8e07352d326d04a239900
import re

import pytest

import conformance_task


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    db_path = tmp_path / "conformance.duckdb"
    _write(
        project_dir / "dmt_project.yml",
        "name: conf_project\n"
        + "config-version: 1\n"
        + "profile: conf_project\n",
    )
    _write(
        project_dir / "profiles.yml",
        "conf_project:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(str(db_path)) + "\n"
        + "      schema: main\n"
        + "      threads: 1\n",
    )
    return project_dir, db_path


def test_ac_conf_004_keep_prints_kept_schema_and_schema_holds_cf_customer(
    tmp_path, capsys, monkeypatch
):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    project_dir, db_path = _make_project(tmp_path)

    conformance_task.main(
        [
            "conformance",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
            "--keep",
        ]
    )
    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err

    assert "kept schema dmt_conformance_" in captured.out, output

    match = re.search(r"kept schema (dmt_conformance_[A-Za-z0-9_]+)", captured.out)
    assert match is not None, output
    schema = match.group(1)

    con = duckdb.connect(database=str(db_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT table_schema, table_name FROM information_schema.tables"
        ).fetchall()
    finally:
        con.close()

    found = [
        r
        for r in rows
        if str(r[0]).lower() == schema.lower() and str(r[1]).lower() == "cf_customer"
    ]
    assert found, (
        "schema " + repr(schema) + " does not hold cf_customer; tables: " + repr(rows)
    )