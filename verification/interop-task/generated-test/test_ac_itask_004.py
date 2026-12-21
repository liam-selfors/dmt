# hotdocs-criterion: sha256:8f39a56f101580e97fc46e27df8c48c81a19f8d8d15a4ceecb2ccde14d2da042
import os

import interop_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)

MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    schema: main\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: name\n"
    "        type: text\n"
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


def _make_project(root):
    project_dir = os.path.join(str(root), "shop")
    _write(os.path.join(project_dir, "dmt_project.yml"), PROJECT_YML)
    _write(os.path.join(project_dir, "profiles.yml"), PROFILES_YML)
    _write(os.path.join(project_dir, "models", "shop.yml"), MODEL_YML)
    return project_dir


def test_dbt_export_writes_refuses_then_overwrites_with_contracts(tmp_path, monkeypatch):
    project_dir = _make_project(tmp_path)
    monkeypatch.setenv("DMT_PROFILES_DIR", project_dir)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    # Run from the project directory so "dbt" resolves identically whether
    # --out is taken relative to the cwd or to the project directory.
    monkeypatch.chdir(project_dir)

    out_dir = os.path.join(project_dir, "dbt")
    sources_file = os.path.join(out_dir, "sources", "main.yml")
    stg_orders = os.path.join(out_dir, "models", "main", "stg_orders.sql")

    argv = ["dbt", "export", "--project-dir", project_dir, "--out", "dbt"]

    first = interop_task.main(list(argv))
    assert first == 0
    assert os.path.isfile(sources_file)
    assert not os.path.exists(stg_orders)

    with open(sources_file, encoding="utf-8") as fh:
        sources_before = fh.read()

    second = interop_task.main(list(argv))
    assert second == 1
    # Refused: nothing new written, existing file untouched.
    assert not os.path.exists(stg_orders)
    with open(sources_file, encoding="utf-8") as fh:
        assert fh.read() == sources_before

    third = interop_task.main(list(argv) + ["--overwrite", "--contracts"])
    assert third == 0
    assert os.path.isfile(sources_file)
    assert os.path.isfile(stg_orders)