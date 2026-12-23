# hotdocs-criterion: sha256:b85fab94e4bad8b654f526b2df92b2a6d95cca0bdae2f1da74a36684e7228c53
import os
import re

import pytest

import interop_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _minimal_project(project_dir, name):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: " + name + "\nconfig-version: 1\n",
    )


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)


def _has_name(text, value):
    pattern = r"name:\s*['\"]?" + re.escape(value) + r"['\"]?\s*$"
    return re.search(pattern, text, re.MULTILINE) is not None


def test_import_warehouse_duckdb_preserve_then_lower(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    _minimal_project(project_dir, "shop")
    db_path = os.path.join(project_dir, "wh.duckdb")
    con = duckdb.connect(db_path)
    con.execute(
        'CREATE TABLE main."Customer" ("Id" BIGINT, '
        'CONSTRAINT pk_cust PRIMARY KEY ("Id"))'
    )
    con.close()
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )

    rc1 = interop_task.main([
        "import", "warehouse", "--project-dir", project_dir,
        "--profiles-dir", project_dir, "--schema", "main", "--out", "m1",
    ])
    out1 = capsys.readouterr()
    assert rc1 == 0, out1.err
    p1 = os.path.join(project_dir, "m1", "main", "Customer.yml")
    assert os.path.isfile(p1), os.listdir(os.path.join(project_dir, "m1", "main"))
    assert "Customer.yml" in os.listdir(os.path.join(project_dir, "m1", "main"))
    with open(p1, encoding="utf-8") as fh:
        t1 = fh.read()
    assert _has_name(t1, "Customer"), t1
    assert _has_name(t1, "Id"), t1

    rc2 = interop_task.main([
        "import", "warehouse", "--project-dir", project_dir,
        "--profiles-dir", project_dir, "--schema", "main", "--out", "m2",
        "--fold-case", "lower", "--no-constraint-names",
    ])
    out2 = capsys.readouterr()
    assert rc2 == 0, out2.err
    m2_main = os.path.join(project_dir, "m2", "main")
    assert "customer.yml" in os.listdir(m2_main), os.listdir(m2_main)
    with open(os.path.join(m2_main, "customer.yml"), encoding="utf-8") as fh:
        t2 = fh.read()
    assert _has_name(t2, "customer"), t2
    assert _has_name(t2, "id"), t2
    assert not _has_name(t2, "Customer"), t2
    assert not _has_name(t2, "Id"), t2


def test_import_warehouse_postgres_unreachable_returns_4(tmp_path, capsys):
    pytest.importorskip("psycopg")
    project_dir = str(tmp_path / "pgproj")
    os.makedirs(project_dir)
    _minimal_project(project_dir, "shop")
    _write(
        os.path.join(project_dir, "profiles.yml"),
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
        "      connect_timeout: 5\n",
    )
    rc = interop_task.main([
        "import", "warehouse", "--project-dir", project_dir,
        "--profiles-dir", project_dir, "--schema", "main", "--out", "m1",
    ])
    captured = capsys.readouterr()
    assert rc == 4
    assert captured.err.strip() != ""