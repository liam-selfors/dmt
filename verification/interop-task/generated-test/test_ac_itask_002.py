# hotdocs-criterion: sha256:cc1f82fe59b922638cf6650d4745d0a182f7f01ad83bc303d0df8e2246361837
"""AC-ITASK-002: `dmt import warehouse` imports a duckdb schema into model files,
refuses to overwrite existing files, and replaces them with --overwrite."""

import os

import pytest

import interop_task


def _make_warehouse(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path)
    try:
        con.execute("CREATE TABLE main.customer (id BIGINT PRIMARY KEY)")
        con.execute(
            "CREATE TABLE main.orders ("
            "id BIGINT PRIMARY KEY, "
            "customer_id BIGINT REFERENCES main.customer(id))"
        )
    finally:
        con.close()


def _make_project(project_dir, db_path):
    os.makedirs(project_dir, exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\n" + "config-version: 1\n")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
        + "      threads: 1\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(profiles)


def test_import_warehouse_writes_refuses_then_overwrites(tmp_path, monkeypatch, capsys):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    db_path = str(tmp_path / "shop" / "warehouse.duckdb")
    _make_warehouse(db_path)
    _make_project(project_dir, db_path)

    argv = [
        "import", "warehouse",
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
        "--schema", "main",
        "--out", "models/imported",
    ]

    customer_yml = os.path.join(project_dir, "models", "imported", "main", "customer.yml")
    orders_yml = os.path.join(project_dir, "models", "imported", "main", "orders.yml")

    # First run: imports both tables.
    capsys.readouterr()
    rc1 = interop_task.main(list(argv))
    out1 = capsys.readouterr().out
    assert rc1 == 0, out1
    assert os.path.isfile(customer_yml)
    assert os.path.isfile(orders_yml)
    assert "Imported 2 table(s)" in out1

    with open(customer_yml) as f:
        customer_text_1 = f.read()
    with open(orders_yml) as f:
        orders_text_1 = f.read()
    assert "customer" in customer_text_1
    assert "orders" in orders_text_1

    # Second run: files exist, no --overwrite -> failure exit code 1.
    rc2 = interop_task.main(list(argv))
    capsys.readouterr()
    assert rc2 == 1
    assert os.path.isfile(customer_yml)
    assert os.path.isfile(orders_yml)

    # Third run with --overwrite: succeeds.
    rc3 = interop_task.main(list(argv) + ["--overwrite"])
    out3 = capsys.readouterr().out
    assert rc3 == 0, out3
    assert os.path.isfile(customer_yml)
    assert os.path.isfile(orders_yml)
    assert "Imported 2 table(s)" in out3