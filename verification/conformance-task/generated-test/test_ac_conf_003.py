# hotdocs-criterion: sha256:2c16bb87d1470f0a54ecf45d0db0ead294c329fbdb75417112aada7ac950cfa5
import json
import os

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


def _write_project(project_dir, db_path):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(str(db_path)) + "\n"
        + "      schema: main\n"
        + "      threads: 1\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")


def _has_pass_line(lines, check):
    for line in lines:
        s = line.strip()
        if s == "PASS " + check:
            return True
        if s.startswith("PASS " + check):
            rest = s[len("PASS " + check):]
            if rest[:1] in (" ", ":", "\t"):
                return True
    return False


def test_ac_conf_003_duckdb_conformance_passes(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = tmp_path / "shop"
    db_path = tmp_path / "conformance.duckdb"
    _write_project(project_dir, db_path)
    monkeypatch.chdir(tmp_path)

    rc = conformance_task.main(
        ["conformance", "--project-dir", str(project_dir)]
    )
    out = capsys.readouterr().out

    assert rc == 0, out

    lines = out.splitlines()
    for check in CHECKS:
        assert _has_pass_line(lines, check), (
            "missing PASS line for " + check + " in output:\n" + out
        )
    assert not any(l.strip().startswith("FAIL ") for l in lines), out
    assert "Conformance: 7/7 checks passed on duckdb" in out, out

    assert db_path.exists()
    con = duckdb.connect(database=str(db_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT schema_name FROM information_schema.schemata"
        ).fetchall()
    finally:
        con.close()
    leftovers = [
        r[0] for r in rows
        if str(r[0]).lower().startswith("dmt_conformance_")
    ]
    assert leftovers == [], leftovers