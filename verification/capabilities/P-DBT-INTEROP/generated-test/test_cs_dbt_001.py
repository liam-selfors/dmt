# hotdocs-criterion: sha256:bc03850d1aba122f919f67a5499443cd0ae1deeda3a37cc9b2fd8ab41c6fa313
"""CS-DBT-001: dbt export writes relationships, unique and not_null tests.

Given a compiled project where orders references customer
When "dmt dbt export --out <dir>" runs
Then <dir> holds a sources YAML whose orders.customer_id column has a
  relationships test to customer.customer_id and whose customer.customer_id
  column has unique and not_null tests
"""

import re
from pathlib import Path

import dbt_exporter  # noqa: F401
import dbt_importer  # noqa: F401
import deploy_task  # noqa: F401
import docs_task  # noqa: F401
import interop_task
import project_config


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" "config-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string(320)\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: \"ref('customer')\"\n",
        encoding="utf-8",
    )


def parse_yaml_via_project_config(text, scratch_dir):
    """Parse YAML text without importing a YAML library.

    The text is embedded, indented, as a value under `vars` of a throwaway
    dmt_project.yml, which project_config.load_project parses for us.
    """
    scratch_dir.mkdir(parents=True, exist_ok=True)
    lines = []
    for line in text.splitlines():
        lines.append(("    " + line) if line.strip() else "")
    body = (
        "name: parsehelper\n"
        "config-version: 1\n"
        "vars:\n"
        "  doc:\n"
        "{% raw %}\n" + "\n".join(lines) + "\n{% endraw %}\n"
    )
    (scratch_dir / "dmt_project.yml").write_text(body, encoding="utf-8")
    project = project_config.load_project(str(scratch_dir))
    return field(project, "vars")["doc"]


def names_of_data_tests(tests):
    names = []
    for t in tests or []:
        if isinstance(t, str):
            names.append(t)
        elif isinstance(t, dict) and len(t) == 1:
            names.append(next(iter(t)))
    return names


def find_named_data_test(tests, name):
    for t in tests or []:
        if isinstance(t, dict) and name in t:
            return t[name]
    return None


def find_by_name(items, name):
    for item in items or []:
        if isinstance(item, dict) and item.get("name") == name:
            return item
    return None


def test_cs_dbt_001_export_has_relationships_unique_not_null(tmp_path, capsys):
    project_dir = tmp_path / "project"
    write_project(project_dir)
    out_dir = tmp_path / "dbt_out"

    code = interop_task.main(
        [
            "dbt",
            "export",
            "--out",
            str(out_dir),
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, (captured.out, captured.err)
    assert out_dir.is_dir(), (captured.out, captured.err)

    yml_files = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert yml_files, "no YAML files written under " + str(out_dir)

    orders_table = None
    customer_table = None
    for i, path in enumerate(yml_files):
        doc = parse_yaml_via_project_config(
            path.read_text(encoding="utf-8"), tmp_path / ("parse" + str(i))
        )
        if not isinstance(doc, dict) or "sources" not in doc:
            continue
        for source in doc.get("sources") or []:
            tables = source.get("tables") if isinstance(source, dict) else None
            o = find_by_name(tables, "orders")
            c = find_by_name(tables, "customer")
            if o is not None and orders_table is None:
                orders_table = o
            if c is not None and customer_table is None:
                customer_table = c

    assert orders_table is not None, "no sources YAML lists table orders"
    assert customer_table is not None, "no sources YAML lists table customer"

    # orders.customer_id has a relationships test to customer.customer_id
    orders_col = find_by_name(orders_table.get("columns"), "customer_id")
    assert orders_col is not None, orders_table
    rel = find_named_data_test(orders_col.get("data_tests"), "relationships")
    assert rel is not None, orders_col
    args = rel.get("arguments", rel) if isinstance(rel, dict) else {}
    to = str(args.get("to", ""))
    assert re.fullmatch(
        r"\s*source\(\s*['\"][^'\"]+['\"]\s*,\s*['\"]customer['\"]\s*\)\s*", to
    ), to
    assert args.get("field") == "customer_id", args

    # customer.customer_id has unique and not_null tests
    customer_col = find_by_name(customer_table.get("columns"), "customer_id")
    assert customer_col is not None, customer_table
    names = names_of_data_tests(customer_col.get("data_tests"))
    assert "unique" in names, customer_col
    assert "not_null" in names, customer_col