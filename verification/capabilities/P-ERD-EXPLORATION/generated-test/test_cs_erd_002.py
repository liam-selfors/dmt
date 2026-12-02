# hotdocs-criterion: sha256:c17f5de588870e6311caab7c4e4cccc2af359bc2c73e176a01e9a4d1c7de988a
import importlib.util
import re
import sys
from pathlib import Path

import dbt_importer
import docs_server
import docs_site
import docs_task
import erd_exporters
import erd_graph
import erd_layout
import erd_viewer_interact
import erd_viewer_render


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
    "      - name: total\n"
    "        type: \"decimal(12,2)\"\n"
    "  - name: order_item\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('orders')\"\n"
    "      - name: quantity\n"
    "        type: integer\n"
)


def write_project(project):
    project.mkdir(parents=True, exist_ok=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(project / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "models").mkdir()
    (project / "models" / "shop.yml").write_text(MODEL)


def common(project):
    return ["--project-dir", str(project), "--profiles-dir", str(project)]


def compile_project(project):
    gen = next(p for p in Path(docs_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "compile-task"
    flat = base / "compile_task.py"
    pkg = base / "compile_task" / "__init__.py"
    path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
    if path is None:
        return
    if "compile_task" in sys.modules and getattr(sys.modules["compile_task"], "__file__", None) and \
            Path(sys.modules["compile_task"].__file__).resolve() == path.resolve():
        compile_task = sys.modules["compile_task"]
    else:
        compile_task = load_module(str(path), "compile_task")
    rc = compile_task.main(["compile"] + common(project))
    assert rc == 0


def test_cs_erd_002_mermaid_export(tmp_path, capsys):
    project = tmp_path / "shop"
    write_project(project)
    compile_project(project)
    capsys.readouterr()

    rc = docs_task.main(["erd", "export", "--format", "mermaid"] + common(project))
    captured = capsys.readouterr()
    assert rc == 0, captured.out + captured.err

    text = captured.out
    lines = text.splitlines()
    assert "erDiagram" in [line.strip() for line in lines], text

    block_re = re.compile(r"^\s+(\w+) \{\s*$")
    blocks = [m.group(1) for m in (block_re.match(line) for line in lines) if m]
    assert sorted(blocks) == ["customer", "order_item", "orders"], text

    rel_re = re.compile(r"^\s+(\w+) (\|\||\|o)--(o\{|o\|) (\w+) : \"[^\"]*\"\s*$")
    rels = [(m.group(1), m.group(4)) for m in (rel_re.match(line) for line in lines) if m]
    assert len(rels) == 2, text
    assert sorted(rels) == [("customer", "orders"), ("orders", "order_item")], text