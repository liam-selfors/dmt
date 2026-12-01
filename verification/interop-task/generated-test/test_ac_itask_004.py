# hotdocs-criterion: sha256:2b89790d4ed03a161db2023deb8ca2d95d083b10ec07ddfc1f5a1997c419e4c7
import os

import interop_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      path: dev.duckdb\n"
    "      schema: main\n"
)

CUSTOMER_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    schema: main\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
)

ORDERS_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    schema: main\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        nullable: false\n"
    "        references: ref('customer')\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(root):
    project = os.path.join(str(root), "shop")
    os.makedirs(project)
    _write(os.path.join(project, "dmt_project.yml"), PROJECT_YML)
    _write(os.path.join(project, "profiles.yml"), PROFILES_YML)
    _write(os.path.join(project, "models", "customer.yml"), CUSTOMER_YML)
    _write(os.path.join(project, "models", "orders.yml"), ORDERS_YML)
    return project


def test_ac_itask_004_dbt_export_refuses_without_overwrite(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _build_project(tmp_path)
    # Run from the project directory so "--out dbt" resolves to the same
    # place whether it is taken relative to the cwd or the project dir.
    monkeypatch.chdir(project)

    out_dir = os.path.join(project, "dbt")
    sources_file = os.path.join(out_dir, "sources", "main.yml")
    stg_orders = os.path.join(out_dir, "models", "main", "stg_orders.sql")

    argv = ["dbt", "export", "--project-dir", project, "--out", "dbt"]

    first = interop_task.main(list(argv))
    assert first == 0
    assert os.path.isfile(sources_file), "first export did not write " + repr(sources_file)
    assert not os.path.exists(stg_orders)

    with open(sources_file, "r", encoding="utf-8") as fh:
        before = fh.read()

    second = interop_task.main(list(argv))
    assert second == 1
    with open(sources_file, "r", encoding="utf-8") as fh:
        assert fh.read() == before
    assert not os.path.exists(stg_orders)

    third = interop_task.main(list(argv) + ["--overwrite", "--contracts"])
    assert third == 0
    assert os.path.isfile(sources_file)
    assert os.path.isfile(stg_orders), "third export did not write " + repr(stg_orders)