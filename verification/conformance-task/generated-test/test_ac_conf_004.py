# hotdocs-criterion: sha256:541ffe6cda6f075dcb424f87c84262b6020da9810bf3ccf328b75b358b3e4e33
import os
import re

import pytest

import conformance_task


def _write_project(project_dir, db_path):
    os.makedirs(project_dir, exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: conf\n")
        fh.write("config-version: 1\n")
        fh.write("profile: conf\n")
    profiles = (
        "conf:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(db_path)) + "\n"
        "      schema: main\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)


def test_ac_conf_004_keep_prints_and_keeps_schema(tmp_path, capsys, monkeypatch):
    duckdb = pytest.importorskip("duckdb")

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = tmp_path / "project"
    db_path = tmp_path / "conf.duckdb"
    _write_project(str(project_dir), db_path)

    conformance_task.main(
        ["conformance", "--project-dir", str(project_dir), "--keep"]
    )
    out = capsys.readouterr().out

    assert "kept schema dmt_conformance_" in out, out

    match = re.search(r"kept schema (dmt_conformance_\S+)", out)
    assert match is not None, out
    schema = match.group(1).strip().strip("\"'`.,;:")
    assert schema.lower().startswith("dmt_conformance_")

    con = duckdb.connect(database=str(db_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT table_schema, table_name FROM information_schema.tables "
            "WHERE lower(table_schema) = lower(?) AND lower(table_name) = 'cf_customer'",
            [schema],
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 1, (schema, rows)