# hotdocs-criterion: sha256:c993715647866236dd1b0b8e9ac2781bedd07a441196a2644a4263918bada8f1
import re
from pathlib import Path

import pytest

import interop_task


def _make_project(tmp_path):
    duckdb = pytest.importorskip("duckdb")
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = (tmp_path / "warehouse.duckdb").resolve()
    con = duckdb.connect(database=str(db_path))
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
        "      path: " + repr(str(db_path)) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles)
    return project


def test_ac_itask_002_import_warehouse_duckdb(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _make_project(tmp_path)
    d = str(project)
    argv = ["import", "warehouse", "--project-dir", d, "--schema", "main",
            "--out", "models/imported"]

    capsys.readouterr()
    rc1 = interop_task.main(list(argv))
    out1 = capsys.readouterr().out
    assert rc1 == 0
    customer = project / "models" / "imported" / "main" / "customer.yml"
    orders = project / "models" / "imported" / "main" / "orders.yml"
    assert customer.is_file()
    assert orders.is_file()
    assert "Imported 2 table(s)" in out1

    rc2 = interop_task.main(list(argv))
    capsys.readouterr()
    assert rc2 == 1

    rc3 = interop_task.main(list(argv) + ["--overwrite"])
    capsys.readouterr()
    assert rc3 == 0
    assert customer.is_file()
    assert orders.is_file()

    orders_text = orders.read_text()
    customer_text = customer.read_text()
    assert re.search(r"""["']?enforcement["']?\s*:\s*["']?native\b""", orders_text), orders_text
    assert "enforcement" not in customer_text, customer_text