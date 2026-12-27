# hotdocs-criterion: sha256:dc4dadf2490cc68001d8800b57f3b63bda02ffeb93d951507840015f448927a6
"""AC-COMP-010: foreign key references resolve per the ref-expression rules.

ref("dims", "date_dim") resolves to entity.dims.date_dim, source("erp",
"regions") to source.shop.erp.regions, ref("ghost") gives E206 mentioning
ghost, and a ref to an entity with enabled: false gives E207.
"""

import importlib.util
import os
import sys
from pathlib import Path

import model_compiler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    for p in Path(model_compiler.__file__).resolve().parents:
        if p.name == "gen":
            return p
    raise AssertionError("no gen directory above model_compiler")


def _project_config():
    base = _gen_dir() / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


MINIMAL_SHOP = "name: shop\nconfig-version: 1\n"
MINIMAL_DIMS = "name: dims\nconfig-version: 1\n"

PROFILES = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)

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
    "sources:\n"
    "  - name: erp\n"
    "    schema: erp\n"
    "    tables:\n"
    "      - name: regions\n"
    "        columns:\n"
    "          - name: region_id\n"
    "            type: bigint\n"
    "        primary_key: [region_id]\n"
)


def _build(tmp_path, shop_model):
    proj = tmp_path / "shop"
    _write(proj / "dmt_project.yml", MINIMAL_SHOP)
    _write(proj / "profiles.yml", PROFILES)
    _write(proj / "dmt_packages" / "dims" / "dmt_project.yml", MINIMAL_DIMS)
    _write(proj / "dmt_packages" / "dims" / "models" / "d.yml", DIMS_MODEL)
    _write(proj / "models" / "m.yml", shop_model)
    pc = _project_config()
    project = pc.load_project(str(proj))
    target = pc.load_target(project, profiles_dir=str(proj))
    return project, target


def _diags(result):
    return list(field(result, "diagnostics"))


def _describe(result):
    return [str(d) for d in _diags(result)]


def test_ref_package_and_source_resolve(tmp_path):
    model = (
        "version: 1\n"
        + SOURCES
        + "entities:\n"
        "  - name: sales\n"
        "    columns:\n"
        "      - name: sale_id\n"
        "        type: bigint\n"
        "      - name: date_id\n"
        "        type: bigint\n"
        "      - name: region_id\n"
        "        type: bigint\n"
        "    primary_key: [sale_id]\n"
        "    foreign_keys:\n"
        "      - columns: [date_id]\n"
        "        references: 'ref(\"dims\", \"date_dim\")'\n"
        "      - columns: [region_id]\n"
        "        references: 'source(\"erp\", \"regions\")'\n"
    )
    project, target = _build(tmp_path, model)
    result = model_compiler.compile_project(project, target)
    assert field(result, "ok") is True, _describe(result)
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.shop.sales" in nodes, list(nodes)
    sales = nodes["entity.shop.sales"]
    fks = list(field(sales, "foreign_keys"))
    by_cols = {tuple(field(fk, "columns")): field(fk, "ref_unique_id") for fk in fks}
    assert by_cols.get(("date_id",)) == "entity.dims.date_dim", by_cols
    assert by_cols.get(("region_id",)) == "source.shop.erp.regions", by_cols


def test_unresolved_ref_is_e206_mentioning_name(tmp_path):
    model = (
        "version: 1\n"
        "entities:\n"
        "  - name: sales\n"
        "    columns:\n"
        "      - name: sale_id\n"
        "        type: bigint\n"
        "      - name: ghost_id\n"
        "        type: bigint\n"
        "    primary_key: [sale_id]\n"
        "    foreign_keys:\n"
        "      - columns: [ghost_id]\n"
        "        references: 'ref(\"ghost\")'\n"
    )
    project, target = _build(tmp_path, model)
    result = model_compiler.compile_project(project, target)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    matches = [
        d for d in _diags(result)
        if field(d, "code") == "E206" and "ghost" in field(d, "message")
    ]
    assert matches, _describe(result)
    assert field(matches[0], "severity") == "error"


def test_ref_to_disabled_entity_is_e207(tmp_path):
    model = (
        "version: 1\n"
        "entities:\n"
        "  - name: old_thing\n"
        "    enabled: false\n"
        "    columns:\n"
        "      - name: old_id\n"
        "        type: bigint\n"
        "    primary_key: [old_id]\n"
        "  - name: sales\n"
        "    columns:\n"
        "      - name: sale_id\n"
        "        type: bigint\n"
        "      - name: old_id\n"
        "        type: bigint\n"
        "    primary_key: [sale_id]\n"
        "    foreign_keys:\n"
        "      - columns: [old_id]\n"
        "        references: 'ref(\"old_thing\")'\n"
    )
    project, target = _build(tmp_path, model)
    result = model_compiler.compile_project(project, target)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    codes = [field(d, "code") for d in _diags(result)]
    assert "E207" in codes, _describe(result)