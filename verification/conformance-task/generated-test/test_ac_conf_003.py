# hotdocs-criterion: sha256:d3fd985795c5e4648ac19eab10914cb66c1143e7ea67b3aef8091814c821a066
import json
import os
import re

import pytest

import conformance_task


CHECKS = [
    "deploy",
    "introspect",
    "idempotent",
    "valid_rows",
    "orphan",
    "integrity_tests",
    "cleanup",
]


def _write_project(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(tmp_path / "conformance.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
        + "      threads: 1\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    return project_dir, db_path


def test_ac_conf_003_conformance_passes_on_duckdb(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))

    project_dir, db_path = _write_project(tmp_path)

    rc = conformance_task.main(["conformance", "--project-dir", str(project_dir)])
    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err

    assert rc == 0, output

    lines = [line.strip() for line in output.splitlines()]
    for check in CHECKS:
        pattern = re.compile(r"^PASS " + re.escape(check) + r"(\s|$|:)")
        assert any(pattern.match(line) for line in lines), (
            "missing PASS line for " + check + "\n" + output
        )
        fail_pattern = re.compile(r"^FAIL " + re.escape(check) + r"(\s|$|:)")
        assert not any(fail_pattern.match(line) for line in lines), output

    assert "Conformance: 7/7 checks passed on duckdb" in output, output

    assert os.path.exists(db_path), "the duckdb database file was not created"
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT schema_name FROM information_schema.schemata"
        ).fetchall()
    finally:
        con.close()
    leftover = [
        r[0] for r in rows
        if r[0] is not None and str(r[0]).lower().startswith("dmt_conformance_")
    ]
    assert leftover == [], "scratch schemas left behind: " + repr(leftover)