# hotdocs-criterion: sha256:c49b758329b92cc10404e66b63b1830e046722f9b0e52d00b405258d76e48e16
import os
from pathlib import Path

import interop_task


MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: score\n"
    "        type: integer\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        nullable: false\n"
    "        references: ref('customer')\n"
    "      - name: amount\n"
    "        type: integer\n"
)


def _make_project(root):
    project = root / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YAML)
    db_path = str(project / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
        "      threads: 1\n"
    )
    return project


def _snapshot(directory):
    result = {}
    if not directory.exists():
        return result
    for p in sorted(directory.rglob("*")):
        if p.is_file():
            result[str(p.relative_to(directory))] = p.read_bytes()
    return result


def test_dbt_export_writes_refuses_then_overwrites_with_contracts(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    project = _make_project(tmp_path)
    # Run from inside the project so "--out dbt" resolves to the same
    # directory whether it is taken relative to the cwd or the project.
    monkeypatch.chdir(project)
    d = str(project)
    out = project / "dbt"

    base = ["dbt", "export", "--project-dir", d, "--profiles-dir", d, "--out", "dbt"]

    # First run: succeeds and writes the sources file.
    rc1 = interop_task.main(list(base))
    assert rc1 == 0
    sources_file = out / "sources" / "main.yml"
    assert sources_file.is_file()
    sources_text = sources_file.read_text()
    assert "customer" in sources_text
    assert "orders" in sources_text
    assert not (out / "models" / "main" / "stg_orders.sql").exists()

    before = _snapshot(out)

    # Second run: files exist, no --overwrite -> refuses with 1, writes nothing.
    rc2 = interop_task.main(list(base))
    assert rc2 == 1
    assert _snapshot(out) == before
    assert not (out / "models" / "main" / "stg_orders.sql").exists()

    # Third run: --overwrite --contracts -> 0 and also writes the staging model.
    rc3 = interop_task.main(list(base) + ["--overwrite", "--contracts"])
    assert rc3 == 0
    assert sources_file.is_file()
    stg_orders = out / "models" / "main" / "stg_orders.sql"
    assert stg_orders.is_file()
    stg_text = stg_orders.read_text()
    assert stg_text.startswith("select\n")
    assert "order_id" in stg_text
    assert "customer_id" in stg_text
    assert "source('main', 'orders')" in stg_text