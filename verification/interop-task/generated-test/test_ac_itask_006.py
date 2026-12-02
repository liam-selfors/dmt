# hotdocs-criterion: sha256:4119031c52edfe4a2d5c67bb7c46471247e182a0cccf67c0df1b948683799296
import os
import re

import pytest

import interop_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _minimal_project(project_dir, name):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: " + name + "\n" + "config-version: 1\n",
    )


def _has_name(text, value):
    pattern = r"name:\s*['\"]?" + re.escape(value) + r"['\"]?\s*$"
    return re.search(pattern, text, re.MULTILINE) is not None


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)


def _duckdb_project(tmp_path):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    _minimal_project(project_dir, "shop")
    db_path = str(tmp_path / "warehouse.duckdb")
    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            'CREATE TABLE main."Customer" ("Id" BIGINT, '
            'CONSTRAINT pk_cust PRIMARY KEY ("Id"))'
        )
    finally:
        con.close()
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    _write(os.path.join(project_dir, "profiles.yml"), profiles)
    return project_dir


def test_import_warehouse_preserve_case_default(tmp_path):
    project_dir = _duckdb_project(tmp_path)
    rc = interop_task.main(
        [
            "import", "warehouse",
            "--project-dir", project_dir,
            "--profiles-dir", project_dir,
            "--schema", "main",
            "--out", "m1",
        ]
    )
    assert rc == 0
    schema_dir = os.path.join(project_dir, "m1", "main")
    assert os.path.isdir(schema_dir)
    assert "Customer.yml" in os.listdir(schema_dir)
    text = _read(os.path.join(schema_dir, "Customer.yml"))
    assert _has_name(text, "Customer")
    assert _has_name(text, "Id")


def test_import_warehouse_fold_lower_no_constraint_names(tmp_path):
    project_dir = _duckdb_project(tmp_path)
    rc = interop_task.main(
        [
            "import", "warehouse",
            "--project-dir", project_dir,
            "--profiles-dir", project_dir,
            "--schema", "main",
            "--out", "m2",
            "--fold-case", "lower",
            "--no-constraint-names",
        ]
    )
    assert rc == 0
    schema_dir = os.path.join(project_dir, "m2", "main")
    assert os.path.isdir(schema_dir)
    listing = os.listdir(schema_dir)
    assert "customer.yml" in listing
    assert "Customer.yml" not in listing
    text = _read(os.path.join(schema_dir, "customer.yml"))
    assert _has_name(text, "customer")
    assert _has_name(text, "id")
    assert not _has_name(text, "Customer")
    assert not _has_name(text, "Id")


def test_import_warehouse_connection_error_returns_4(tmp_path, capsys):
    pytest.importorskip("psycopg")
    project_dir = str(tmp_path / "shop_pg")
    os.makedirs(project_dir)
    _minimal_project(project_dir, "shop")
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
        "      connect_retries: 0\n"
        "      connect_timeout: 5\n"
    )
    _write(os.path.join(project_dir, "profiles.yml"), profiles)
    capsys.readouterr()
    rc = interop_task.main(
        [
            "import", "warehouse",
            "--project-dir", project_dir,
            "--profiles-dir", project_dir,
            "--schema", "public",
            "--out", "m3",
        ]
    )
    captured = capsys.readouterr()
    assert rc == 4
    assert captured.err.strip() != ""