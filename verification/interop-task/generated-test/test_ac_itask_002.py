# hotdocs-criterion: sha256:463ec0309cfee0e9191cf5d7ed91254fa4687cba6d7fd892f7b5cf713e4c8fc4
import os

import pytest

import interop_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(tmp_path):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    _write(os.path.join(project_dir, "dmt_project.yml"),
           "name: shop\nconfig-version: 1\n")
    db_path = os.path.join(project_dir, "warehouse.duckdb")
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
        "      schema: main\n"
        "      path: " + repr(db_path) + "\n"
    )
    _write(os.path.join(project_dir, "profiles.yml"), profiles)
    return project_dir


def _argv(project_dir, extra=()):
    return [
        "import", "warehouse",
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
        "--schema", "main",
        "--out", "models/imported",
    ] + list(extra)


def test_import_warehouse_writes_then_refuses_then_overwrites(tmp_path, capsys):
    project_dir = _make_project(tmp_path)
    out_main = os.path.join(project_dir, "models", "imported", "main")
    customer_yml = os.path.join(out_main, "customer.yml")
    orders_yml = os.path.join(out_main, "orders.yml")

    rc1 = interop_task.main(_argv(project_dir))
    captured1 = capsys.readouterr()
    assert rc1 == 0, captured1.out + captured1.err
    assert os.path.isfile(customer_yml)
    assert os.path.isfile(orders_yml)
    assert "Imported 2 table(s)" in captured1.out

    with open(customer_yml, encoding="utf-8") as fh:
        assert "customer" in fh.read()
    with open(orders_yml, encoding="utf-8") as fh:
        assert "orders" in fh.read()

    rc2 = interop_task.main(_argv(project_dir))
    captured2 = capsys.readouterr()
    assert rc2 == 1, captured2.out + captured2.err
    assert os.path.isfile(customer_yml)
    assert os.path.isfile(orders_yml)

    rc3 = interop_task.main(_argv(project_dir, ["--overwrite"]))
    captured3 = capsys.readouterr()
    assert rc3 == 0, captured3.out + captured3.err
    assert os.path.isfile(customer_yml)
    assert os.path.isfile(orders_yml)
    assert "Imported 2 table(s)" in captured3.out