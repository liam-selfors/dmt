# hotdocs-criterion: sha256:0b22e5689d4f812eeb98bb07c6549037caac9bf569cbadc70b2dd8854fdac775
"""AC-COMP-010: foreign key `references` resolution (R-COMP-010).

Given a minimal project "shop", a minimal project "dims" installed at
dmt_packages/dims/ declaring entity "date_dim", the root project declaring
source erp with table regions, and foreign keys referencing
ref("dims", "date_dim"), source("erp", "regions"), ref("ghost") and an entity
whose target has enabled false; when compile_project runs, the first two
resolve to entity.dims.date_dim and source.shop.erp.regions, ref("ghost")
gives E206 mentioning ghost, and the disabled target gives E207.
"""
import importlib.util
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


def _project_config_module():
    gen = next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def _write(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


DIMS_MODEL = [
    "version: 1",
    "entities:",
    "  - name: date_dim",
    "    columns:",
    "      - name: date_id",
    "        type: bigint",
    "    primary_key: [date_id]",
]

SOURCES_BLOCK = [
    "version: 1",
    "sources:",
    "  - name: erp",
    "    schema: erp_raw",
    "    tables:",
    "      - name: regions",
    "        columns:",
    "          - name: region_id",
    "            type: bigint",
    "        primary_key: [region_id]",
]

VALID_ENTITIES = [
    "entities:",
    "  - name: orders",
    "    columns:",
    "      - name: order_id",
    "        type: bigint",
    "      - name: date_id",
    "        type: bigint",
    "      - name: region_id",
    "        type: bigint",
    "    primary_key: [order_id]",
    "    foreign_keys:",
    "      - columns: [date_id]",
    "        references: 'ref(\"dims\", \"date_dim\")'",
    "      - columns: [region_id]",
    "        references: 'source(\"erp\", \"regions\")'",
]

FULL_ENTITIES = [
    "entities:",
    "  - name: orders",
    "    columns:",
    "      - name: order_id",
    "        type: bigint",
    "      - name: date_id",
    "        type: bigint",
    "      - name: region_id",
    "        type: bigint",
    "      - name: ghost_id",
    "        type: bigint",
    "      - name: retired_id",
    "        type: bigint",
    "    primary_key: [order_id]",
    "    foreign_keys:",
    "      - columns: [date_id]",
    "        references: 'ref(\"dims\", \"date_dim\")'",
    "      - columns: [region_id]",
    "        references: 'source(\"erp\", \"regions\")'",
    "      - columns: [ghost_id]",
    "        references: 'ref(\"ghost\")'",
    "      - columns: [retired_id]",
    "        references: 'ref(\"retired\")'",
    "  - name: retired",
    "    enabled: false",
    "    columns:",
    "      - name: retired_id",
    "        type: bigint",
    "    primary_key: [retired_id]",
]


def _build_project(root, entity_lines):
    root.mkdir(parents=True, exist_ok=True)
    _write(root / "dmt_project.yml", ["name: shop", "config-version: 1"])
    _write(
        root / "profiles.yml",
        [
            "shop:",
            "  target: dev",
            "  outputs:",
            "    dev:",
            "      type: duckdb",
            "      schema: main",
            "      path: dev.duckdb",
        ],
    )
    dims = root / "dmt_packages" / "dims"
    _write(dims / "dmt_project.yml", ["name: dims", "config-version: 1"])
    _write(dims / "models" / "d.yml", DIMS_MODEL)
    _write(root / "models" / "shop.yml", SOURCES_BLOCK + entity_lines)


def _compile(root):
    pc = _project_config_module()
    project = pc.load_project(str(root))
    target = pc.load_target(project, profiles_dir=str(root))
    return model_compiler.compile_project(project, target)


def _diag_summary(result):
    return [
        (field(d, "severity"), field(d, "code"), field(d, "message"))
        for d in field(result, "diagnostics")
    ]


def test_valid_refs_resolve_to_package_entity_and_source_table(tmp_path):
    root = tmp_path / "shop_ok"
    _build_project(root, VALID_ENTITIES)

    result = _compile(root)

    summary = _diag_summary(result)
    errors = [d for d in summary if d[0] == "error"]
    assert errors == [], summary
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    assert "entity.dims.date_dim" in nodes
    assert "source.shop.erp.regions" in nodes
    orders = nodes["entity.shop.orders"]
    by_columns = {
        tuple(field(fk, "columns")): field(fk, "ref_unique_id")
        for fk in field(orders, "foreign_keys")
    }
    assert by_columns[("date_id",)] == "entity.dims.date_dim"
    assert by_columns[("region_id",)] == "source.shop.erp.regions"


def test_ghost_ref_is_e206_and_disabled_target_is_e207(tmp_path):
    root = tmp_path / "shop_full"
    _build_project(root, FULL_ENTITIES)

    result = _compile(root)

    summary = _diag_summary(result)

    e206 = [d for d in summary if d[1] == "E206"]
    assert any("ghost" in d[2] for d in e206), summary
    assert all(d[0] == "error" for d in e206), summary

    e207 = [d for d in summary if d[1] == "E207"]
    assert e207, summary
    assert all(d[0] == "error" for d in e207), summary

    # The first two references resolve: neither is reported as unresolved.
    for d in e206:
        assert "date_dim" not in d[2], summary
        assert "regions" not in d[2], summary

    assert field(result, "manifest") is None