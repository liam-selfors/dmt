# hotdocs-criterion: sha256:38a7c501b228eb29a99b91c0fb7675e68e29f5c54c81a3d8af970b33bcafa523
import os
import re

import pytest

import interop_task


def write_minimal_project(project_dir, name):
    os.makedirs(project_dir, exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: " + name + "\n" + "config-version: 1\n")


def name_line_pattern(value):
    # matches a YAML "name: <value>" entry, optionally list-dashed and quoted
    return re.compile(
        r"^\s*(-\s+)?name:\s*['\"]?" + re.escape(value) + r"['\"]?\s*$",
        re.MULTILINE,
    )


def read_text(path):
    with open(path) as fh:
        return fh.read()


def test_import_warehouse_duckdb_preserve_and_lower(tmp_path, monkeypatch):
    duckdb = pytest.importorskip("duckdb")

    project_dir = str(tmp_path / "shop")
    write_minimal_project(project_dir, "shop")

    db_path = str(tmp_path / "warehouse.duckdb")
    con = duckdb.connect(database=db_path)
    con.execute(
        'CREATE TABLE main."Customer" ("Id" BIGINT, '
        'CONSTRAINT pk_cust PRIMARY KEY ("Id"))'
    )
    con.close()

    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
        "      threads: 1\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)

    monkeypatch.setenv("DMT_PROFILES_DIR", project_dir)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    rc1 = interop_task.main(
        ["import", "warehouse", "--project-dir", project_dir,
         "--schema", "main", "--out", "m1"]
    )
    assert rc1 == 0

    m1_main = os.path.join(project_dir, "m1", "main")
    assert os.path.isdir(m1_main)
    assert "Customer.yml" in os.listdir(m1_main)
    text1 = read_text(os.path.join(m1_main, "Customer.yml"))
    assert name_line_pattern("Customer").search(text1), text1
    assert name_line_pattern("Id").search(text1), text1

    rc2 = interop_task.main(
        ["import", "warehouse", "--project-dir", project_dir,
         "--schema", "main", "--out", "m2",
         "--fold-case", "lower", "--no-constraint-names"]
    )
    assert rc2 == 0

    m2_main = os.path.join(project_dir, "m2", "main")
    assert os.path.isdir(m2_main)
    assert "customer.yml" in os.listdir(m2_main)
    text2 = read_text(os.path.join(m2_main, "customer.yml"))
    assert name_line_pattern("customer").search(text2), text2
    assert name_line_pattern("id").search(text2), text2
    assert not name_line_pattern("Customer").search(text2), text2
    assert not name_line_pattern("Id").search(text2), text2


def test_import_warehouse_unreachable_postgres_returns_4(tmp_path, monkeypatch, capsys):
    pytest.importorskip("psycopg")

    project_dir = str(tmp_path / "shop")
    write_minimal_project(project_dir, "shop")

    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      host: " + repr("127.0.0.1") + "\n"
        "      port: 1\n"
        "      user: " + repr("dmt") + "\n"
        "      password: " + repr("dmt") + "\n"
        "      dbname: " + repr("dmt") + "\n"
        "      schema: public\n"
        "      threads: 1\n"
        "      connect_timeout: 5\n"
        "      connect_retries: 0\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)

    monkeypatch.setenv("DMT_PROFILES_DIR", project_dir)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    capsys.readouterr()
    rc = interop_task.main(
        ["import", "warehouse", "--project-dir", project_dir,
         "--schema", "public", "--out", "m3"]
    )
    captured = capsys.readouterr()
    assert rc == 4
    assert captured.err.strip() != ""