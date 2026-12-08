# hotdocs-criterion: sha256:a37e18e24934437c412565f078a9af11099066461fc1096cb99c8e7917e4d59a
import copy
import dataclasses
import importlib.util
import inspect
import os
import re
import sys
from pathlib import Path

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    starts = []
    try:
        starts.append(Path(migration_planner.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve() / "x")
    candidates = []
    for start in starts:
        for parent in start.parents:
            if parent.name == "gen":
                candidates.append(parent)
            candidates.append(parent / "gen")
    for gen in candidates:
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat.resolve()
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg.resolve()
    raise AssertionError("cannot locate dependency " + slug)


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    path = _dependency_path(slug)
    return load_module(str(path), module_name)


def _deps():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")
    return mt, dc


def _make_dx_class(dc):
    class Dx(dc.BaseDialect):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            base_caps = dc.BaseDialect().capabilities
            if dataclasses.is_dataclass(base_caps):
                caps = dataclasses.replace(base_caps, index_blocks_alter=True)
            else:
                caps = copy.deepcopy(base_caps)
                setattr(caps, "index_blocks_alter", True)
            self.capabilities = caps

    return Dx


def _col(mt, name, type_, physical, renamed_from=None, catalog=False):
    return mt.Column(
        name=name,
        type=type_,
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={"physical_type": physical} if catalog else {},
        renamed_from=renamed_from,
    )


def _idx(mt, name, cols):
    return mt.Index(name=name, columns=list(cols), unique=False)


def _node(mt, unique_id, resource_type, package, name, columns, indexes, path):
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=indexes,
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=path,
    )


def _manifest(mt, project_name, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(n, "unique_id"): n for n in nodes},
    )


def _build(mt):
    catalog_orders = _node(
        mt,
        "table.core.orders",
        "table",
        None,
        "orders",
        [
            _col(mt, "id", "integer", "INTEGER", catalog=True),
            _col(mt, "note", "string", "VARCHAR", catalog=True),
            _col(mt, "legacy", "string", "VARCHAR", catalog=True),
        ],
        [_idx(mt, "ix_note", ["note"]), _idx(mt, "ix_old", ["legacy"])],
        None,
    )
    catalog_items = _node(
        mt,
        "table.core.items",
        "table",
        None,
        "items",
        [
            _col(mt, "id", "integer", "INTEGER", catalog=True),
            _col(mt, "sku", "string", "VARCHAR", catalog=True),
        ],
        [_idx(mt, "ix_sku", ["sku"])],
        None,
    )
    catalog = _manifest(mt, None, [catalog_orders, catalog_items])

    orders = _node(
        mt,
        "entity.shop.orders",
        "entity",
        "shop",
        "orders",
        [
            _col(mt, "id", "integer", "INTEGER"),
            _col(mt, "memo", "string", "VARCHAR", renamed_from="note"),
        ],
        [_idx(mt, "ix_note", ["memo"]), _idx(mt, "ix_new", ["id"])],
        "models/orders.yml",
    )
    items = _node(
        mt,
        "entity.shop.items",
        "entity",
        "shop",
        "items",
        [
            _col(mt, "id", "integer", "INTEGER"),
            _col(mt, "sku", "string", "VARCHAR"),
            _col(mt, "qty", "integer", "INTEGER"),
        ],
        [_idx(mt, "ix_sku", ["sku"])],
        "models/items.yml",
    )
    manifest = _manifest(mt, "shop", [orders, items])
    return manifest, catalog


def _run_plan(mt, dialect):
    manifest, catalog = _build(mt)
    kwargs = {}
    try:
        params = inspect.signature(migration_planner.plan).parameters
    except (TypeError, ValueError):
        params = {}
    if "allow_destructive" in params:
        kwargs["allow_destructive"] = True
    return migration_planner.plan(manifest, catalog, dialect, **kwargs)


def _strip(name):
    name = name.strip().strip(";")
    return name.strip('"').strip("`").strip("[").strip("]")


def _classify(step):
    sql = field(step, "sql")
    if isinstance(sql, (list, tuple)):
        sql = " ".join(sql)
    text = " ".join(str(sql).split())
    upper = text.upper()
    m = re.match(r"DROP\s+INDEX\s+(?:IF\s+EXISTS\s+)?(\S+)", text, re.IGNORECASE)
    if m:
        name = _strip(m.group(1).split(".")[-1])
        return ("drop_index", name.lower())
    m = re.match(
        r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+(\S+)\s+ON\s+\S+\s*\(([^)]*)\)",
        text,
        re.IGNORECASE,
    )
    if m:
        name = _strip(m.group(1).split(".")[-1])
        cols = tuple(_strip(c).lower() for c in m.group(2).split(","))
        return ("create_index", name.lower(), cols)
    if "RENAME COLUMN" in upper:
        return ("rename_column",)
    m = re.search(r"DROP\s+COLUMN\s+(?:IF\s+EXISTS\s+)?(\S+)", text, re.IGNORECASE)
    if m:
        return ("drop_column", _strip(m.group(1)).lower())
    return ("other", field(step, "kind"), text)


def _steps_for(p, relation_key):
    return [s for s in field(p, "steps") if field(s, "relation_key") == relation_key]


def test_ac_plan_011_index_blocks_alter_dialect():
    mt, dc = _deps()
    Dx = _make_dx_class(dc)
    dialect = Dx()
    assert dialect.capabilities.index_blocks_alter is True
    p = _run_plan(mt, dialect)

    orders = _steps_for(p, "core.orders")
    tokens = [_classify(s) for s in orders]
    expected = [
        ("drop_index", "ix_note"),
        ("drop_index", "ix_old"),
        ("rename_column",),
        ("create_index", "ix_note", ("memo",)),
        ("create_index", "ix_new", ("id",)),
        ("drop_column", "legacy"),
    ]
    assert tokens == expected, tokens

    phases = [field(s, "phase") for s in orders]
    assert phases == [
        "drop_constraint",
        "drop_constraint",
        "rename",
        "index",
        "index",
        "drop",
    ], phases

    items = _steps_for(p, "core.items")
    assert len(items) == 1, [_classify(s) for s in items]
    assert field(items[0], "kind") == "add_column"


def test_ac_plan_011_base_dialect_uses_diff_index_changes():
    mt, dc = _deps()
    dialect = dc.BaseDialect()
    assert dialect.capabilities.index_blocks_alter is False
    p = _run_plan(mt, dialect)

    orders = _steps_for(p, "core.orders")
    tokens = [_classify(s) for s in orders]

    rename_positions = [i for i, t in enumerate(tokens) if t[0] == "rename_column"]
    assert len(rename_positions) == 1, tokens
    rename_pos = rename_positions[0]

    for i, t in enumerate(tokens):
        if t[0] == "drop_index" and t[1] in ("ix_note", "ix_old"):
            assert i > rename_pos, tokens

    creates = [(i, t) for i, t in enumerate(tokens) if t[0] == "create_index"]
    drops = [(i, t) for i, t in enumerate(tokens) if t[0] == "drop_index"]

    assert sorted(t for _, t in creates) == sorted(
        [("create_index", "ix_note", ("memo",)), ("create_index", "ix_new", ("id",))]
    ), tokens
    assert sorted(t for _, t in drops) == sorted(
        [("drop_index", "ix_note"), ("drop_index", "ix_old")]
    ), tokens

    for i, _ in creates:
        assert field(orders[i], "phase") == "index"
    for i, _ in drops:
        assert field(orders[i], "phase") == "drop"

    last_create = max(i for i, _ in creates)
    for i, _ in drops:
        assert i > last_create, tokens