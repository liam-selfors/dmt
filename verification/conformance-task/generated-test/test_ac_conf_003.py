# hotdocs-criterion: sha256:b18a2ca4a6657f71f35740d93fc141b8535abe628c19466cc0ede52b23f1d5f1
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


def _write_project(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(tmp_path / "conformance.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    return project_dir, db_path


def test_ac_conf_003_all_checks_pass_on_duckdb(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir, db_path = _write_project(tmp_path)

    rc = conformance_task.main(["conformance", "--project-dir", str(project_dir)])
    out = capsys.readouterr().out

    assert rc == 0, out
    lines = [line.strip() for line in out.splitlines()]
    for check in CHECKS:
        assert ("PASS " + check) in lines, (check, out)
    assert not any(line.startswith("FAIL ") for line in lines), out
    assert "Conformance: 7/7 checks passed on duckdb" in out, out

    assert os.path.exists(db_path)
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT schema_name FROM information_schema.schemata"
        ).fetchall()
    finally:
        con.close()
    leftover = [
        r[0] for r in rows if str(r[0]).lower().startswith("dmt_conformance_")
    ]
    assert leftover == [], leftover