# hotdocs-criterion: sha256:e048c69c70d0d0cbbe6bfc1c4e98681e53381bdc170b36b56a2a1b31ba76f4b7
import os
import re

import pytest

import interop_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _minimal_project(project_dir):
    _write(os.path.join(project_dir, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")


def _has_name(text, value):
    pattern = r"name:\s*['\"]?" + re.escape(value) + r"['\"]?\s*$"
    return re.search(pattern, text, re.MULTILINE) is not None


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)


def _duckdb_project(tmp_path):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    _minimal_project(project_dir)
    db_path = os.path.join(project_dir, "wh.duckdb")
    con = duckdb.connect(db_path)
    con.execute('CREATE TABLE main."Customer" ("Id" BIGINT, CONSTRAINT pk_cust PRIMARY KEY ("Id"))')
    con.close()
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + repr(db_path) + "\n"
    )
    _write(os.path.join(project_dir, "profiles.yml"), profiles)
    return project_dir


def test_import_warehouse_preserve_case(tmp_path):
    project_dir = _duckdb_project(tmp_path)
    rc = interop_task.main([
        "import", "warehouse", "--project-dir", project_dir,
        "--profiles-dir", project_dir,
        "--schema", "main", "--out", "m1",
    ])
    assert rc == 0
    schema_dir = os.path.join(project_dir, "m1", "main")
    assert "Customer.yml" in os.listdir(schema_dir)
    with open(os.path.join(schema_dir, "Customer.yml"), encoding="utf-8") as fh:
        text = fh.read()
    assert _has_name(text, "Customer")
    assert _has_name(text, "Id")


def test_import_warehouse_fold_lower_no_constraint_names(tmp_path):
    project_dir = _duckdb_project(tmp_path)
    rc = interop_task.main([
        "import", "warehouse", "--project-dir", project_dir,
        "--profiles-dir", project_dir,
        "--schema", "main", "--out", "m2",
        "--fold-case", "lower", "--no-constraint-names",
    ])
    assert rc == 0
    schema_dir = os.path.join(project_dir, "m2", "main")
    assert "customer.yml" in os.listdir(schema_dir)
    assert "Customer.yml" not in os.listdir(schema_dir)
    with open(os.path.join(schema_dir, "customer.yml"), encoding="utf-8") as fh:
        text = fh.read()
    assert _has_name(text, "customer")
    assert _has_name(text, "id")
    assert not _has_name(text, "Customer")
    assert not _has_name(text, "Id")


def test_import_warehouse_connection_failure_returns_4(tmp_path, capsys):
    pytest.importorskip("psycopg")
    project_dir = str(tmp_path / "pgproj")
    os.makedirs(project_dir)
    _minimal_project(project_dir)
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
        "      connect_timeout: 5\n"
        "      connect_retries: 0\n"
    )
    _write(os.path.join(project_dir, "profiles.yml"), profiles)
    capsys.readouterr()
    rc = interop_task.main([
        "import", "warehouse", "--project-dir", project_dir,
        "--profiles-dir", project_dir,
        "--schema", "public", "--out", "m3",
    ])
    captured = capsys.readouterr()
    assert rc == 4
    assert captured.err.strip() != ""