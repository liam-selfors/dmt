# hotdocs-criterion: sha256:0b22e5689d4f812eeb98bb07c6549037caac9bf569cbadc70b2dd8854fdac775
import importlib.util
import os
import sys
from pathlib import Path

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _project_config():
    base = _gen_dir() / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "project_config")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


DIMS_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: date_dim\n"
    "    columns:\n"
    "      - name: date_id\n"
    "        type: bigint\n"
    "    primary_key: [date_id]\n"
)

SOURCES = (
    "version: 1\n"
    "sources:\n"
    "  - name: erp\n"
    "    schema: erp_raw\n"
    "    tables:\n"
    "      - name: regions\n"
    "        columns:\n"
    "          - name: region_id\n"
    "            type: bigint\n"
    "        primary_key: [region_id]\n"
)


def _orders_model(extra_columns, extra_fks, extra_entities):
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "      - name: date_id\n"
        "        type: bigint\n"
        "      - name: region_id\n"
        "        type: bigint\n"
    )
    for col in extra_columns:
        text += "      - name: " + col + "\n" + "        type: bigint\n"
    text += (
        "    primary_key: [order_id]\n"
        "    foreign_keys:\n"
        "      - columns: [date_id]\n"
        "        references: 'ref(\"dims\", \"date_dim\")'\n"
        "      - columns: [region_id]\n"
        "        references: 'source(\"erp\", \"regions\")'\n"
    )
    for col, ref_text in extra_fks:
        text += (
            "      - columns: [" + col + "]\n"
            "        references: " + "'" + ref_text + "'" + "\n"
        )
    text += extra_entities
    return text


def _build(tmp_path, extra_columns=(), extra_fks=(), extra_entities=""):
    proj = tmp_path / "shop"
    _write(proj / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(
        proj / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n",
    )
    _write(proj / "dmt_packages" / "dims" / "dmt_project.yml", "name: dims\nconfig-version: 1\n")
    _write(proj / "dmt_packages" / "dims" / "models" / "d.yml", DIMS_MODEL)
    _write(proj / "models" / "sources.yml", SOURCES)
    _write(proj / "models" / "orders.yml", _orders_model(extra_columns, extra_fks, extra_entities))
    pc = _project_config()
    project = pc.load_project(str(proj))
    target = pc.load_target(project, profiles_dir=str(proj), target="dev")
    return project, target


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def test_valid_refs_resolve_to_unique_ids(tmp_path):
    project, target = _build(tmp_path)
    result = model_compiler.compile_project(project, target)
    diags = field(result, "diagnostics")
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.dims.date_dim" in nodes
    assert "source.shop.erp.regions" in nodes
    orders = nodes["entity.shop.orders"]
    by_cols = {}
    for fk in field(orders, "foreign_keys"):
        by_cols[tuple(field(fk, "columns"))] = field(fk, "ref_unique_id")
    assert by_cols[("date_id",)] == "entity.dims.date_dim"
    assert by_cols[("region_id",)] == "source.shop.erp.regions"


def test_ghost_ref_is_e206_mentioning_ghost(tmp_path):
    project, target = _build(
        tmp_path,
        extra_columns=["ghost_id"],
        extra_fks=[("ghost_id", 'ref("ghost")')],
    )
    result = model_compiler.compile_project(project, target)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    e206 = [d for d in field(result, "diagnostics") if field(d, "code") == "E206"]
    assert e206, _codes(result)
    assert any("ghost" in field(d, "message") for d in e206), [field(d, "message") for d in e206]
    assert all(field(d, "severity") == "error" for d in e206)


def test_disabled_target_is_e207(tmp_path):
    disabled = (
        "  - name: old_dim\n"
        "    enabled: false\n"
        "    columns:\n"
        "      - name: old_id\n"
        "        type: bigint\n"
        "    primary_key: [old_id]\n"
    )
    project, target = _build(
        tmp_path,
        extra_columns=["old_id"],
        extra_fks=[("old_id", 'ref("old_dim")')],
        extra_entities=disabled,
    )
    result = model_compiler.compile_project(project, target)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    e207 = [d for d in field(result, "diagnostics") if field(d, "code") == "E207"]
    assert e207, _codes(result)
    assert all(field(d, "severity") == "error" for d in e207)