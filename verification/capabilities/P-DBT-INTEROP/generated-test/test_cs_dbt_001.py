# hotdocs-criterion: sha256:8f86113069a7c9ff9c91ac5198a366b5808988a9826c3d7feac02f68200a3d50
"""CS-DBT-001: dmt dbt export writes sources YAML with relationship, unique
and not_null tests derived from the model's keys."""

import importlib.util
import re
import sys
from pathlib import Path

import dbt_exporter
import dbt_importer
import deploy_task
import docs_task
import interop_task
import project_config


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir(parents=True, exist_ok=True)
    (models / "shop.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string(320)\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "        references: \"ref('customer')\"\n"
    )


def _find_compile_task():
    here = Path(interop_task.__file__).resolve()
    gen = next((p for p in here.parents if p.name == "gen"), None)
    if gen is None:
        return None
    base = gen / "compile-task"
    flat = base / "compile_task.py"
    pkg = base / "compile_task" / "__init__.py"
    if flat.is_file():
        return flat
    if pkg.is_file():
        return pkg
    return None


def _indent(line):
    return len(line) - len(line.lstrip(" "))


_NAME_RE = re.compile(r"""^-\s+name:\s*['"]?([^'"\s]+)['"]?\s*$""")


def _item_blocks(lines, start, end, name):
    """Yield (begin, finish) line ranges of list items '- name: <name>'."""
    i = start
    while i < end:
        stripped = lines[i].strip()
        m = _NAME_RE.match(stripped)
        if m and m.group(1) == name:
            dash_indent = _indent(lines[i])
            j = i + 1
            while j < end:
                if lines[j].strip() and _indent(lines[j]) <= dash_indent:
                    break
                j += 1
            yield (i, j)
            i = j
        else:
            i += 1


def _column_block_text(text, table, column):
    lines = text.splitlines()
    for t_begin, t_end in _item_blocks(lines, 0, len(lines), table):
        for c_begin, c_end in _item_blocks(lines, t_begin + 1, t_end, column):
            return "\n".join(lines[c_begin:c_end])
    return None


def test_cs_dbt_001_sources_yaml_has_key_derived_tests(tmp_path, capsys):
    project_dir = tmp_path / "project"
    _write_project(project_dir)
    out_dir = tmp_path / "dbt_out"

    common = ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]

    compile_path = _find_compile_task()
    if compile_path is not None:
        compile_task = load_module(str(compile_path), "compile_task")
        rc = compile_task.main(["compile"] + common)
        captured = capsys.readouterr()
        assert rc == 0, "compile failed: " + captured.out + captured.err

    rc = interop_task.main(["dbt", "export", "--out", str(out_dir)] + common)
    captured = capsys.readouterr()
    assert rc == 0, "dbt export failed: " + captured.out + captured.err

    assert out_dir.is_dir(), "export did not create the output directory"
    yml_files = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    source_files = [p for p in yml_files if re.search(r"(^|\n)sources:", p.read_text())]
    assert source_files, "no sources YAML under " + str(out_dir) + ": " + repr(
        [str(p) for p in yml_files]
    )

    orders_col = None
    customer_col = None
    for path in source_files:
        text = path.read_text()
        if orders_col is None:
            orders_col = _column_block_text(text, "orders", "customer_id")
        if customer_col is None:
            customer_col = _column_block_text(text, "customer", "customer_id")

    assert orders_col is not None, "orders.customer_id column not found in sources YAML"
    assert customer_col is not None, "customer.customer_id column not found in sources YAML"

    # orders.customer_id -> relationships test to customer.customer_id
    assert "relationships" in orders_col, orders_col
    assert re.search(
        r"""source\(\s*['"][^'"]+['"]\s*,\s*['"]customer['"]\s*\)""", orders_col
    ), orders_col
    assert re.search(r"""field:\s*['"]?customer_id['"]?""", orders_col), orders_col

    # customer.customer_id -> unique and not_null tests
    assert re.search(r"(?<![\w.])not_null(?!\w)", customer_col), customer_col
    assert re.search(r"(?<![\w.])unique(?!\w)", customer_col), customer_col