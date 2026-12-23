# hotdocs-criterion: sha256:2e101cb14a43c123706e1bba336f2ee409c29aaf15c08612c01b98f56509ef36
import os
import re

import pytest

import interop_task


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(tmp_path):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write(str(project_dir / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")

    db_path = str(project_dir / "warehouse.duckdb")
    con = duckdb.connect(database=db_path)
    try:
        con.execute("CREATE TABLE main.customer (id BIGINT PRIMARY KEY)")
        con.execute(
            "CREATE TABLE main.orders (id BIGINT PRIMARY KEY, "
            "customer_id BIGINT REFERENCES customer(id))"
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
        "      threads: 1\n"
    )
    _write(str(project_dir / "profiles.yml"), profiles)
    return str(project_dir)


def _argv(project_dir, extra=None):
    argv = [
        "import",
        "warehouse",
        "--project-dir",
        project_dir,
        "--profiles-dir",
        project_dir,
        "--schema",
        "main",
        "--out",
        "models/imported",
    ]
    if extra:
        argv.extend(extra)
    return argv


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def test_ac_itask_002_import_warehouse_writes_files_and_native_fk(tmp_path, capsys, monkeypatch):
    project_dir = _make_project(tmp_path)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    out_main = os.path.join(project_dir, "models", "imported", "main")
    customer_path = os.path.join(out_main, "customer.yml")
    orders_path = os.path.join(out_main, "orders.yml")

    # First run: succeeds and writes both files
    rc1 = interop_task.main(_argv(project_dir))
    out1 = capsys.readouterr().out
    assert rc1 == 0, out1
    assert os.path.isfile(customer_path)
    assert os.path.isfile(orders_path)
    assert "Imported 2 table(s)" in out1

    # Second run: files exist, no --overwrite -> 1
    rc2 = interop_task.main(_argv(project_dir))
    capsys.readouterr()
    assert rc2 == 1

    # Third run with --overwrite -> 0
    rc3 = interop_task.main(_argv(project_dir, ["--overwrite"]))
    out3 = capsys.readouterr().out
    assert rc3 == 0, out3
    assert os.path.isfile(customer_path)
    assert os.path.isfile(orders_path)

    orders_text = _read(orders_path)
    customer_text = _read(customer_path)

    assert "foreign_keys" in orders_text
    assert re.search(r"""["']?enforcement["']?\s*:\s*["']?native["']?""", orders_text), orders_text
    assert "enforcement" not in customer_text, customer_text