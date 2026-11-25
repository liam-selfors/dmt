# hotdocs-criterion: sha256:8b35df955cf4bb098b556e3967916c17b648f9efb024c7c0eef2e22e7e06767c
import os

import interop_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(tmp_path):
    project_dir = tmp_path / "shop"
    profiles_dir = tmp_path / "profiles"
    project_dir.mkdir()
    profiles_dir.mkdir()

    _write(str(project_dir / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")

    db_path = str(tmp_path / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    _write(str(profiles_dir / "profiles.yml"), profiles)

    model = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: integer\n"
        "        primary_key: true\n"
        "      - name: region_id\n"
        "        type: integer\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: integer\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: integer\n"
        "        nullable: false\n"
        "        references: " + repr("ref('customer')") + "\n"
        "      - name: amount\n"
        "        type: integer\n"
    )
    _write(str(project_dir / "models" / "shop.yml"), model)
    return project_dir, profiles_dir


def test_dbt_export_writes_refuses_then_overwrites_with_contracts(tmp_path, monkeypatch):
    project_dir, profiles_dir = _build_project(tmp_path)
    # Run from the project dir so a relative "--out dbt" resolves the same
    # whether it is taken relative to the cwd or to the project dir.
    monkeypatch.chdir(str(project_dir))

    base = [
        "dbt", "export",
        "--project-dir", str(project_dir),
        "--profiles-dir", str(profiles_dir),
        "--out", "dbt",
    ]

    out_dir = project_dir / "dbt"
    sources_file = out_dir / "sources" / "main.yml"
    stg_orders = out_dir / "models" / "main" / "stg_orders.sql"

    # First run: succeeds and writes the sources file.
    rc1 = interop_task.main(list(base))
    assert rc1 == 0
    assert sources_file.is_file()
    first_text = sources_file.read_text(encoding="utf-8")
    assert "customer" in first_text
    assert "orders" in first_text
    assert not stg_orders.exists()

    # Second run: files exist and --overwrite is absent -> refused, nothing written.
    rc2 = interop_task.main(list(base))
    assert rc2 == 1
    assert sources_file.read_text(encoding="utf-8") == first_text
    assert not stg_orders.exists()

    # Third run: --overwrite --contracts succeeds and also writes stg_orders.sql.
    rc3 = interop_task.main(list(base) + ["--overwrite", "--contracts"])
    assert rc3 == 0
    assert sources_file.is_file()
    assert stg_orders.is_file()
    sql = stg_orders.read_text(encoding="utf-8")
    assert sql.startswith("select\n")
    assert "source('main', 'orders')" in sql