# hotdocs-criterion: sha256:b6283e75e568a9664ccf773660f5a15dc268d6ce40a8e07352d326d04a239900
import re
from pathlib import Path

import pytest

import conformance_task


def _write_project(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    db_path = str(tmp_path / "conformance.duckdb")
    (project_dir / "dmt_project.yml").write_text(
        "name: conf\n"
        "config-version: 1\n"
        "profile: conf\n"
    )
    (project_dir / "profiles.yml").write_text(
        "conf:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    return project_dir, db_path


def test_ac_conf_004_keep_prints_kept_schema_and_keeps_tables(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir, db_path = _write_project(tmp_path)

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

    out = capsys.readouterr().out
    assert "kept schema dmt_conformance_" in out, out
    match = re.search(r"kept schema (dmt_conformance_[A-Za-z0-9_]*)", out)
    assert match is not None, out
    schema = match.group(1)

    assert Path(db_path).exists()
    con = duckdb.connect(database=db_path)
    try:
        rows = con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE lower(table_schema) = lower(?) AND lower(table_name) = 'cf_customer'",
            [schema],
        ).fetchall()
    finally:
        con.close()
    assert len(rows) == 1, (schema, rows)