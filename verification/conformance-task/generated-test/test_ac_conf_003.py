# hotdocs-criterion: sha256:d3fd985795c5e4648ac19eab10914cb66c1143e7ea67b3aef8091814c821a066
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
        "name: shop\n" + "config-version: 1\n"
    )
    db_path = str(tmp_path / "conformance.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles)
    return str(project_dir), db_path


def test_conformance_all_checks_pass_on_duckdb(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    project_dir, db_path = _write_project(tmp_path)

    rc = conformance_task.main(
        ["conformance", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    captured = capsys.readouterr()
    out = captured.out

    assert rc == 0, "stdout:\n" + out + "\nstderr:\n" + captured.err

    lines = [line.strip() for line in out.splitlines()]
    for check in CHECKS:
        pattern = re.compile(r"^PASS " + re.escape(check) + r"\b")
        assert any(pattern.match(line) for line in lines), (
            "missing PASS line for " + check + " in:\n" + out
        )
    assert not any(line.startswith("FAIL ") for line in lines), out

    assert "Conformance: 7/7 checks passed on duckdb" in out, out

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
    assert leftover == [], "scratch schemas left behind: " + repr(leftover)