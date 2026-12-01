# hotdocs-criterion: sha256:611d076eddc9ce43d8a317716c056bc15ba6b8a578ad1d62e9b24c89a63c7a52
"""AC-ITASK-006: `dmt import warehouse` introspects, converts and writes model files.

Covers: R-ITASK-002
"""
import os
import re

import pytest

import interop_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _minimal_project(project_dir, profiles_text):
    _write(os.path.join(project_dir, "dmt_project.yml"),
           "name: shop\n" + "config-version: 1\n")
    _write(os.path.join(project_dir, "profiles.yml"), profiles_text)


def _has_name(text, value):
    pattern = (r"name:\s*['\"]?" + re.escape(value) + r"['\"]?\s*(?:[,}\n]|$)")
    return re.search(pattern, text, re.MULTILINE) is not None


@pytest.fixture
def clean_env(monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)


def test_import_warehouse_duckdb_preserve_and_lower(tmp_path, clean_env, capfd):
    duckdb = pytest.importorskip("duckdb")

    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    db_path = str(tmp_path / "warehouse.duckdb")

    con = duckdb.connect(db_path)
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
    _minimal_project(project_dir, profiles)

    rc1 = interop_task.main([
        "import", "warehouse",
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
        "--schema", "main",
        "--out", "m1",
    ])
    out1 = capfd.readouterr()
    assert rc1 == 0, out1.err

    m1_schema_dir = os.path.join(project_dir, "m1", "main")
    assert os.path.isdir(m1_schema_dir)
    assert "Customer.yml" in os.listdir(m1_schema_dir)
    with open(os.path.join(m1_schema_dir, "Customer.yml"), encoding="utf-8") as fh:
        text1 = fh.read()
    assert _has_name(text1, "Customer"), text1
    assert _has_name(text1, "Id"), text1

    rc2 = interop_task.main([
        "import", "warehouse",
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
        "--schema", "main",
        "--out", "m2",
        "--fold-case", "lower",
        "--no-constraint-names",
    ])
    out2 = capfd.readouterr()
    assert rc2 == 0, out2.err

    m2_schema_dir = os.path.join(project_dir, "m2", "main")
    assert os.path.isdir(m2_schema_dir)
    assert "customer.yml" in os.listdir(m2_schema_dir)
    with open(os.path.join(m2_schema_dir, "customer.yml"), encoding="utf-8") as fh:
        text2 = fh.read()
    assert _has_name(text2, "customer"), text2
    assert _has_name(text2, "id"), text2
    assert not _has_name(text2, "Customer"), text2
    assert not _has_name(text2, "Id"), text2


def test_import_warehouse_unreachable_postgres_returns_4(tmp_path, clean_env, capfd):
    pytest.importorskip("psycopg")

    project_dir = str(tmp_path / "proj_pg")
    os.makedirs(project_dir)
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      host: 127.0.0.1\n"
        "      port: 1\n"
        "      user: dmt\n"
        "      password: dmt\n"
        "      dbname: dmt\n"
        "      schema: public\n"
        "      connect_retries: 0\n"
        "      connect_timeout: 5\n"
    )
    _minimal_project(project_dir, profiles)

    rc = interop_task.main([
        "import", "warehouse",
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
        "--schema", "public",
        "--out", "m3",
    ])
    captured = capfd.readouterr()
    assert rc == 4, (captured.out, captured.err)
    assert captured.err.strip() != ""