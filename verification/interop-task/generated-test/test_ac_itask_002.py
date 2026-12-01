# hotdocs-criterion: sha256:3eac8243ca7dfdef41cb6e559a0c7c08626d4ecc68f1db04b734a8d724111494
import os

import pytest

import interop_task


def _make_project(tmp_path):
    duckdb = pytest.importorskip("duckdb")
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(tmp_path / "warehouse.duckdb")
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
    return str(project)


def test_ac_itask_002_import_warehouse_writes_then_refuses_then_overwrites(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = _make_project(tmp_path)
    monkeypatch.chdir(project_dir)

    argv = [
        "import",
        "warehouse",
        "--project-dir",
        project_dir,
        "--schema",
        "main",
        "--out",
        "models/imported",
    ]

    capsys.readouterr()
    rc1 = interop_task.main(list(argv))
    out1 = capsys.readouterr().out
    assert rc1 == 0, out1
    customer = os.path.join(project_dir, "models", "imported", "main", "customer.yml")
    orders = os.path.join(project_dir, "models", "imported", "main", "orders.yml")
    assert os.path.isfile(customer)
    assert os.path.isfile(orders)
    assert "Imported 2 table(s)" in out1

    rc2 = interop_task.main(list(argv))
    capsys.readouterr()
    assert rc2 == 1
    assert os.path.isfile(customer)
    assert os.path.isfile(orders)

    rc3 = interop_task.main(list(argv) + ["--overwrite"])
    out3 = capsys.readouterr().out
    assert rc3 == 0, out3
    assert os.path.isfile(customer)
    assert os.path.isfile(orders)