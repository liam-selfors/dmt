# hotdocs-criterion: sha256:41f17ff39a18c03743fa654aa39aa0ac8fba6143cc73306c4c9d9af74e04338d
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


def _dep(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _write(path, text):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w", encoding="utf-8") as fh:
        fh.write(text)


MINIMAL_SHOP = "name: shop\nconfig-version: 1\n"
MINIMAL_DIMS = "name: dims\nconfig-version: 1\n"

DIMS_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: date_dim\n"
    "    columns:\n"
    "      - name: date_id\n"
    "        type: bigint\n"
    "    primary_key: [date_id]\n"
)

SOURCES_MODEL = (
    "version: 1\n"
    "sources:\n"
    "  - name: erp\n"
    "    schema: raw\n"
    "    tables:\n"
    "      - name: regions\n"
    "        columns:\n"
    "          - name: region_id\n"
    "            type: bigint\n"
    "        primary_key: [region_id]\n"
)

GOOD_ORDERS = (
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
    "    primary_key: [order_id]\n"
    "    foreign_keys:\n"
    "      - columns: [date_id]\n"
    "        references: 'ref(\"dims\", \"date_dim\")'\n"
    "      - columns: [region_id]\n"
    "        references: 'source(\"erp\", \"regions\")'\n"
)

GHOST_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: haunted\n"
    "    columns:\n"
    "      - name: haunted_id\n"
    "        type: bigint\n"
    "      - name: ghost_id\n"
    "        type: bigint\n"
    "    primary_key: [haunted_id]\n"
    "    foreign_keys:\n"
    "      - columns: [ghost_id]\n"
    "        references: 'ref(\"ghost\")'\n"
)

DISABLED_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: old_thing\n"
    "    enabled: false\n"
    "    columns:\n"
    "      - name: old_id\n"
    "        type: bigint\n"
    "    primary_key: [old_id]\n"
    "  - name: uses_old\n"
    "    columns:\n"
    "      - name: uses_old_id\n"
    "        type: bigint\n"
    "      - name: old_id\n"
    "        type: bigint\n"
    "    primary_key: [uses_old_id]\n"
    "    foreign_keys:\n"
    "      - columns: [old_id]\n"
    "        references: 'ref(\"old_thing\")'\n"
)


def _build(tmp_path, extra_models):
    proj = tmp_path / "shop"
    _write(proj / "dmt_project.yml", MINIMAL_SHOP)
    _write(proj / "dmt_packages" / "dims" / "dmt_project.yml", MINIMAL_DIMS)
    _write(proj / "dmt_packages" / "dims" / "models" / "d.yml", DIMS_MODEL)
    _write(proj / "models" / "sources.yml", SOURCES_MODEL)
    for name, text in extra_models.items():
        _write(proj / "models" / name, text)
    return proj


def _compile(proj):
    pc = _dep("project-config")
    project = pc.load_project(str(proj))
    defaults = field(project, "defaults")
    if isinstance(defaults, dict):
        if defaults.get("schema") is None:
            defaults["schema"] = "main"
        if defaults.get("audit_schema") is None:
            defaults["audit_schema"] = "main"
    target = pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    return model_compiler.compile_project(project, target)


def _errors(result):
    return [d for d in field(result, "diagnostics") if field(d, "severity") == "error"]


def test_package_ref_and_source_resolve(tmp_path):
    proj = _build(tmp_path, {"orders.yml": GOOD_ORDERS})
    result = _compile(proj)
    errs = _errors(result)
    assert result.ok, [str(d) for d in errs]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.dims.date_dim" in nodes
    assert "source.shop.erp.regions" in nodes
    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    by_col = {tuple(field(fk, "columns")): field(fk, "ref_unique_id") for fk in fks}
    assert by_col[("date_id",)] == "entity.dims.date_dim"
    assert by_col[("region_id",)] == "source.shop.erp.regions"


def test_unresolved_ref_is_e206(tmp_path):
    proj = _build(tmp_path, {"orders.yml": GOOD_ORDERS, "ghost.yml": GHOST_MODEL})
    result = _compile(proj)
    assert not result.ok
    assert field(result, "manifest") is None
    e206 = [d for d in _errors(result) if field(d, "code") == "E206"]
    assert e206, [str(d) for d in field(result, "diagnostics")]
    assert any("ghost" in field(d, "message") for d in e206)


def test_ref_to_disabled_entity_is_e207(tmp_path):
    proj = _build(tmp_path, {"orders.yml": GOOD_ORDERS, "disabled.yml": DISABLED_MODEL})
    result = _compile(proj)
    assert not result.ok
    assert field(result, "manifest") is None
    codes = [field(d, "code") for d in _errors(result)]
    assert "E207" in codes, [str(d) for d in field(result, "diagnostics")]