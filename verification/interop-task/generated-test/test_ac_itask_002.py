# hotdocs-criterion: sha256:f2be811956c1bdaf2f90ae02c6fab662fc5b882522ffb2edbd665a2030eae556
import json
import os

import pytest

import interop_task


def _make_project(tmp_path):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )

    db_path = str(project_dir / "warehouse.duckdb")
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
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    return project_dir


def test_import_warehouse_writes_files_refuses_existing_and_overwrites(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = _make_project(tmp_path)
    d = str(project_dir)

    argv = [
        "import", "warehouse",
        "--project-dir", d,
        "--profiles-dir", d,
        "--schema", "main",
        "--out", "models/imported",
    ]

    capsys.readouterr()
    rc1 = interop_task.main(list(argv))
    out1 = capsys.readouterr().out
    assert rc1 == 0, out1

    out_dir = project_dir / "models" / "imported" / "main"
    customer = out_dir / "customer.yml"
    orders = out_dir / "orders.yml"
    assert customer.is_file()
    assert orders.is_file()
    assert "Imported 2 table(s)" in out1

    customer_before = customer.read_text(encoding="utf-8")
    orders_before = orders.read_text(encoding="utf-8")

    rc2 = interop_task.main(list(argv))
    capsys.readouterr()
    assert rc2 == 1
    # Existing files are left in place.
    assert customer.read_text(encoding="utf-8") == customer_before
    assert orders.read_text(encoding="utf-8") == orders_before

    rc3 = interop_task.main(list(argv) + ["--overwrite"])
    out3 = capsys.readouterr().out
    assert rc3 == 0, out3
    assert customer.is_file()
    assert orders.is_file()
    assert os.path.getsize(str(customer)) > 0
    assert os.path.getsize(str(orders)) > 0