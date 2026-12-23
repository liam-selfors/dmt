# hotdocs-criterion: sha256:8b6a6a2e8b941caa1078f751c384b6457e2a3975f9553fe491a12811e1b45db4
import re
from pathlib import Path

import pytest

import interop_task


def _make_project(tmp_path):
    duckdb = pytest.importorskip("duckdb")
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(project / "warehouse.duckdb")
    con = duckdb.connect(database=db_path)
    try:
        con.execute("CREATE TABLE main.customer (id BIGINT PRIMARY KEY)")
        con.execute(
            "CREATE TABLE main.orders (id BIGINT PRIMARY KEY, "
            "customer_id BIGINT REFERENCES main.customer(id))"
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
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    return project


def _argv(project, *extra):
    return [
        "import",
        "warehouse",
        "--project-dir",
        str(project),
        "--profiles-dir",
        str(project),
        "--schema",
        "main",
        "--out",
        "models/imported",
    ] + list(extra)


def _check_files(project):
    out = project / "models" / "imported" / "main"
    customer = out / "customer.yml"
    orders = out / "orders.yml"
    assert customer.is_file()
    assert orders.is_file()
    orders_text = orders.read_text(encoding="utf-8")
    customer_text = customer.read_text(encoding="utf-8")
    assert re.search(r"enforcement:\s*['\"]?native['\"]?\s*$", orders_text, re.M), orders_text
    assert "enforcement" not in customer_text, customer_text


def test_ac_itask_002_import_warehouse_duckdb(tmp_path, capsys):
    project = _make_project(tmp_path)

    rc1 = interop_task.main(_argv(project))
    out1 = capsys.readouterr().out
    assert rc1 == 0, out1
    assert "Imported 2 table(s)" in out1
    _check_files(project)

    rc2 = interop_task.main(_argv(project))
    capsys.readouterr()
    assert rc2 == 1

    rc3 = interop_task.main(_argv(project, "--overwrite"))
    out3 = capsys.readouterr().out
    assert rc3 == 0, out3
    _check_files(project)