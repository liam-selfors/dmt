# hotdocs-criterion: sha256:1a747e1627bbf1d59f58dfd0012f3b388493411f8b58b290a085201a68f9a1fc
import json
import re

import pytest

import conformance_task


PROJECT_NAME = "conf_proj"


def make_project(tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = tmp_path / "conformance.duckdb"
    (project_dir / "dmt_project.yml").write_text(
        "name: " + PROJECT_NAME + "\n"
        + "config-version: 1\n"
        + "profile: " + PROJECT_NAME + "\n"
    )
    (project_dir / "profiles.yml").write_text(
        PROJECT_NAME + ":\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(str(db_path)) + "\n"
        + "      schema: main\n"
    )
    return project_dir, db_path


def test_ac_conf_004_keep_prints_and_keeps_schema(tmp_path, capsys, monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    project_dir, db_path = make_project(tmp_path)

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

    assert "kept schema dmt_conformance_" in out
    match = re.search(r"kept schema (dmt_conformance_[A-Za-z0-9_]*)", out)
    assert match is not None
    schema = match.group(1)

    con = duckdb.connect(database=str(db_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE lower(table_schema) = lower(?) AND lower(table_name) = 'cf_customer'",
            [schema],
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 1, "schema " + schema + " no longer holds cf_customer"