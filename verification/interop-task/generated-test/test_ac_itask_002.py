# hotdocs-criterion: sha256:59a4ab3441337f46816d0a171cc8682170b4f0286d406298c94f2ec073e2ced8
import json
import re
from pathlib import Path

import pytest

import interop_task


def _write_project(tmp_path):
    duckdb = pytest.importorskip("duckdb")

    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )

    db_path = str((tmp_path / "warehouse.duckdb").resolve())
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
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    return project


ENFORCEMENT_NATIVE = re.compile(r"""enforcement['"]?\s*:\s*['"]?native['"]?""")


def test_import_warehouse_writes_files_refuses_existing_and_overwrites(
    tmp_path, monkeypatch, capsys
):
    project = _write_project(tmp_path)
    monkeypatch.setenv("DMT_PROFILES_DIR", str(project))
    monkeypatch.delenv("DMT_TARGET", raising=False)

    argv = [
        "import",
        "warehouse",
        "--project-dir",
        str(project),
        "--schema",
        "main",
        "--out",
        "models/imported",
    ]

    out_dir = project / "models" / "imported" / "main"
    customer_yml = out_dir / "customer.yml"
    orders_yml = out_dir / "orders.yml"

    # First run
    capsys.readouterr()
    rc1 = interop_task.main(list(argv))
    captured1 = capsys.readouterr()
    assert rc1 == 0, captured1.out + captured1.err
    assert customer_yml.is_file()
    assert orders_yml.is_file()
    assert "Imported 2 table(s)" in captured1.out

    orders_text = orders_yml.read_text(encoding="utf-8")
    customer_text = customer_yml.read_text(encoding="utf-8")
    assert ENFORCEMENT_NATIVE.search(orders_text), orders_text
    assert "enforcement" not in customer_text, customer_text

    # Second run: files exist, no --overwrite
    rc2 = interop_task.main(list(argv))
    capsys.readouterr()
    assert rc2 == 1

    # Third run: --overwrite
    rc3 = interop_task.main(list(argv) + ["--overwrite"])
    captured3 = capsys.readouterr()
    assert rc3 == 0, captured3.out + captured3.err
    assert customer_yml.is_file()
    assert orders_yml.is_file()

    orders_text = orders_yml.read_text(encoding="utf-8")
    customer_text = customer_yml.read_text(encoding="utf-8")
    assert ENFORCEMENT_NATIVE.search(orders_text), orders_text
    assert "enforcement" not in customer_text, customer_text