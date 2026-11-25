# hotdocs-criterion: sha256:caab3fbc1b27f715b9b668eeb86fc551fc37d0718178bcbc0903b1df35ce6271
import os
import re

import pytest

import conformance_task


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / "models").mkdir()
    db_path = str(project_dir / "dev.duckdb")
    _write(
        str(project_dir / "dmt_project.yml"),
        "name: conf\n" + "config-version: 1\n" + "profile: conf\n",
    )
    _write(
        str(project_dir / "profiles.yml"),
        "conf:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
    )
    return str(project_dir), db_path


def test_keep_prints_kept_schema_and_schema_still_holds_cf_customer(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir, db_path = _make_project(tmp_path)

    conformance_task.main(
        [
            "conformance",
            "--project-dir",
            project_dir,
            "--profiles-dir",
            project_dir,
            "--keep",
        ]
    )
    captured = capsys.readouterr()
    output = captured.out + captured.err

    assert "kept schema dmt_conformance_" in captured.out
    match = re.search(r"kept schema (dmt_conformance_[A-Za-z0-9_]*)", captured.out)
    assert match is not None, output
    schema = match.group(1)

    assert os.path.exists(db_path)
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE lower(table_schema) = lower(?) AND lower(table_name) = 'cf_customer'",
            [schema],
        ).fetchall()
    finally:
        con.close()
    assert len(rows) == 1, output