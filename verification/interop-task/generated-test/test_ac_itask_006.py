# hotdocs-criterion: sha256:fdb988b289f995e12552821439d0eb646d58a5da5fcaa7492eacda876031a88e
import json
import os
import re

import pytest

import interop_task


def _write_project(project_dir, profile_text):
    os.makedirs(project_dir, exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profile_text)


def _clean_env(monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)


def _has_name(text, name):
    pattern = r"name:\s*['\"]?" + re.escape(name) + r"['\"]?\s*$"
    return re.search(pattern, text, re.MULTILINE) is not None


def test_import_warehouse_duckdb_fold_and_names(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    _clean_env(monkeypatch)

    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    db_path = str(tmp_path / "proj" / "dev.duckdb")
    con = duckdb.connect(database=db_path)
    con.execute(
        'CREATE TABLE main."Customer" ("Id" BIGINT, CONSTRAINT pk_cust PRIMARY KEY ("Id"))'
    )
    con.close()

    profile = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    _write_project(project_dir, profile)

    rc1 = interop_task.main(
        ["import", "warehouse", "--project-dir", project_dir,
         "--schema", "main", "--out", "m1"]
    )
    out1 = capsys.readouterr()
    assert rc1 == 0, out1.err

    m1_dir = os.path.join(project_dir, "m1", "main")
    assert "Customer.yml" in os.listdir(m1_dir)
    with open(os.path.join(m1_dir, "Customer.yml")) as fh:
        text1 = fh.read()
    assert _has_name(text1, "Customer"), text1
    assert _has_name(text1, "Id"), text1

    rc2 = interop_task.main(
        ["import", "warehouse", "--project-dir", project_dir,
         "--schema", "main", "--out", "m2",
         "--fold-case", "lower", "--no-constraint-names"]
    )
    out2 = capsys.readouterr()
    assert rc2 == 0, out2.err

    m2_dir = os.path.join(project_dir, "m2", "main")
    assert "customer.yml" in os.listdir(m2_dir)
    with open(os.path.join(m2_dir, "customer.yml")) as fh:
        text2 = fh.read()
    assert _has_name(text2, "customer"), text2
    assert _has_name(text2, "id"), text2
    assert not _has_name(text2, "Customer"), text2
    assert not _has_name(text2, "Id"), text2


def test_import_warehouse_connection_error_returns_4(tmp_path, monkeypatch, capsys):
    pytest.importorskip("psycopg")
    _clean_env(monkeypatch)

    project_dir = str(tmp_path / "pgproj")
    profile = (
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
    _write_project(project_dir, profile)

    rc = interop_task.main(
        ["import", "warehouse", "--project-dir", project_dir,
         "--schema", "main", "--out", "m1"]
    )
    captured = capsys.readouterr()
    assert rc == 4
    assert captured.err.strip() != ""