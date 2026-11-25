# hotdocs-criterion: sha256:3582acaf1e638f298ed960973e075ff75c7a94b72ed102a5045078cd5caf4799
import os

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


def write_project(project_dir, db_path):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\n" + "config-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(db_path)) + "\n"
        "      schema: main\n"
        "      threads: 1\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)


def test_conformance_all_checks_pass_on_duckdb(tmp_path, capsys, monkeypatch):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    db_path = tmp_path / "conformance.duckdb"
    write_project(str(project_dir), db_path)

    # Make the profiles.yml in the project directory discoverable however the
    # default profiles directory is resolved.
    monkeypatch.chdir(str(project_dir))
    monkeypatch.setenv("DMT_PROFILES_DIR", str(project_dir))
    monkeypatch.setenv("DBT_PROFILES_DIR", str(project_dir))

    rc = conformance_task.main(["conformance", "--project-dir", str(project_dir)])

    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err
    lines = [line.strip() for line in output.splitlines()]

    assert rc == 0, output
    for check in CHECKS:
        assert ("PASS " + check) in lines, "missing PASS " + check + " in:\n" + output
    assert not any(line.startswith("FAIL ") for line in lines), output
    assert "Conformance: 7/7 checks passed on duckdb" in output, output

    import duckdb

    con = duckdb.connect(database=str(db_path))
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