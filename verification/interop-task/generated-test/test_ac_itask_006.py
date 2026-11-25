# hotdocs-criterion: sha256:ac20930f861bb47e840733cf277937d9717a69cbc9e006a1cdd945d81f5646c9
import json
import os
import re

import pytest

import interop_task


def _name_present(text, name):
    pattern = r"""(?m)^[\s-]*name:\s*["']?""" + re.escape(name) + r"""["']?\s*$"""
    return re.search(pattern, text) is not None


def _write_project(root, profile_output_lines):
    project_dir = os.path.join(root, "proj")
    os.makedirs(project_dir)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    profiles_dir = os.path.join(root, "profiles")
    os.makedirs(profiles_dir)
    text = "shop:\n  target: dev\n  outputs:\n    dev:\n"
    for line in profile_output_lines:
        text += "      " + line + "\n"
    with open(os.path.join(profiles_dir, "profiles.yml"), "w") as fh:
        fh.write(text)
    return project_dir, profiles_dir


def test_import_warehouse_fold_case_constraint_names_and_connection_error(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    db_path = str(tmp_path / "wh.duckdb")
    con = duckdb.connect(database=db_path)
    con.execute(
        'CREATE TABLE main."Customer" ("Id" BIGINT, CONSTRAINT pk_cust PRIMARY KEY ("Id"))'
    )
    con.close()

    project_dir, profiles_dir = _write_project(
        str(tmp_path / "a"),
        [
            "type: duckdb",
            "path: " + json.dumps(db_path),
            "schema: main",
        ],
    )

    # First run: preserve case by default for duckdb
    rc1 = interop_task.main(
        [
            "import", "warehouse",
            "--project-dir", project_dir,
            "--profiles-dir", profiles_dir,
            "--schema", "main",
            "--out", "m1",
        ]
    )
    capsys.readouterr()
    assert rc1 == 0
    m1_dir = os.path.join(project_dir, "m1", "main")
    assert "Customer.yml" in os.listdir(m1_dir)
    with open(os.path.join(m1_dir, "Customer.yml")) as fh:
        text1 = fh.read()
    assert _name_present(text1, "Customer")
    assert _name_present(text1, "Id")

    # Second run: lower-cased, no constraint names
    rc2 = interop_task.main(
        [
            "import", "warehouse",
            "--project-dir", project_dir,
            "--profiles-dir", profiles_dir,
            "--schema", "main",
            "--out", "m2",
            "--fold-case", "lower",
            "--no-constraint-names",
        ]
    )
    capsys.readouterr()
    assert rc2 == 0
    m2_dir = os.path.join(project_dir, "m2", "main")
    assert "customer.yml" in os.listdir(m2_dir)
    with open(os.path.join(m2_dir, "customer.yml")) as fh:
        text2 = fh.read()
    assert _name_present(text2, "customer")
    assert _name_present(text2, "id")
    assert not _name_present(text2, "Customer")
    assert not _name_present(text2, "Id")


def test_import_warehouse_connection_error_returns_4(tmp_path, capsys):
    pytest.importorskip("psycopg")

    project_dir, profiles_dir = _write_project(
        str(tmp_path / "b"),
        [
            "type: postgres",
            "host: " + json.dumps("127.0.0.1"),
            "port: 1",
            "user: " + json.dumps("u"),
            "password: " + json.dumps("p"),
            "dbname: " + json.dumps("db"),
            "schema: public",
            "connect_retries: 0",
            "connect_timeout: 5",
        ],
    )
    capsys.readouterr()
    rc = interop_task.main(
        [
            "import", "warehouse",
            "--project-dir", project_dir,
            "--profiles-dir", profiles_dir,
            "--schema", "main",
            "--out", "m3",
        ]
    )
    captured = capsys.readouterr()
    assert rc == 4
    assert captured.err.strip() != ""