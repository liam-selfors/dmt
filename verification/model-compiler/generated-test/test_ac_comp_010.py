# hotdocs-criterion: sha256:7d6f449cb12aae109eaa35da089b374b7bfd85b33af3815dcb47b1847150e122
import importlib.util
import sys
import types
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
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _project_config_module():
    gen = _gen_dir()
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "project_config")


def _make_target(pc):
    kwargs = dict(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    cls = getattr(pc, "TargetConfig", None)
    if cls is not None:
        return cls(**kwargs)
    return types.SimpleNamespace(**kwargs)


DIMS_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: date_dim\n"
    "    columns:\n"
    "      - name: date_id\n"
    "        type: bigint\n"
    "    primary_key: [date_id]\n"
)

SOURCES_BLOCK = (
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

ORDERS_ENTITY = (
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

BAD_ENTITIES = (
    "  - name: ghostly\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "      - name: ghost_id\n"
    "        type: bigint\n"
    "    primary_key: [id]\n"
    "    foreign_keys:\n"
    "      - columns: [ghost_id]\n"
    "        references: \"ref('ghost')\"\n"
    "  - name: legacy\n"
    "    enabled: false\n"
    "    columns:\n"
    "      - name: legacy_id\n"
    "        type: bigint\n"
    "    primary_key: [legacy_id]\n"
    "  - name: uses_legacy\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "      - name: legacy_id\n"
    "        type: bigint\n"
    "    primary_key: [id]\n"
    "    foreign_keys:\n"
    "      - columns: [legacy_id]\n"
    "        references: \"ref('legacy')\"\n"
)


def _build_project(root, include_bad):
    proj = root / "shop"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    dims = proj / "dmt_packages" / "dims"
    (dims / "models").mkdir(parents=True)
    (dims / "dmt_project.yml").write_text("name: dims\nconfig-version: 1\n")
    (dims / "models" / "d.yml").write_text(DIMS_MODEL)
    text = "version: 1\n" + SOURCES_BLOCK + "entities:\n" + ORDERS_ENTITY
    if include_bad:
        text = text + BAD_ENTITIES
    (proj / "models" / "m.yml").write_text(text)
    return proj


def _compile(proj):
    pc = _project_config_module()
    project = pc.load_project(str(proj))
    target = _make_target(pc)
    defaults = field(project, "defaults")
    if isinstance(defaults, dict):
        if defaults.get("schema") is None:
            defaults["schema"] = "main"
        if defaults.get("audit_schema") is None:
            defaults["audit_schema"] = "main"
    return model_compiler.compile_project(project, target)


def _diags(result):
    return list(field(result, "diagnostics"))


def test_refs_resolve_to_package_entity_and_source(tmp_path):
    proj = _build_project(tmp_path, include_bad=False)
    result = _compile(proj)
    diags = _diags(result)
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.dims.date_dim" in nodes
    assert "source.shop.erp.regions" in nodes
    orders = nodes["entity.shop.orders"]
    fks = list(field(orders, "foreign_keys"))
    by_col = {}
    for fk in fks:
        by_col[tuple(field(fk, "columns"))] = field(fk, "ref_unique_id")
    assert by_col.get(("date_id",)) == "entity.dims.date_dim"
    assert by_col.get(("region_id",)) == "source.shop.erp.regions"


def test_ghost_ref_e206_and_disabled_target_e207(tmp_path):
    proj = _build_project(tmp_path, include_bad=True)
    result = _compile(proj)
    diags = _diags(result)
    rendered = [str(d) for d in diags]

    assert field(result, "manifest") is None

    e206 = [d for d in diags if field(d, "code") == "E206"]
    assert any("ghost" in field(d, "message") for d in e206), rendered
    for d in e206:
        assert field(d, "severity") == "error"

    e207 = [d for d in diags if field(d, "code") == "E207"]
    assert e207, rendered
    for d in e207:
        assert field(d, "severity") == "error"

    # The package ref and the source ref still resolve: no E206 about them.
    for d in e206:
        msg = field(d, "message")
        assert "date_dim" not in msg, rendered
        assert "regions" not in msg, rendered