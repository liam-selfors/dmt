# hotdocs-criterion: sha256:fccd3838f88f94a9f4230d730df9c537f55f3581b962691603ce058e1e5ca1a6
import importlib.util
import sys
import types
from pathlib import Path

import pytest

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _module_from_engine_globals(module_name, required_attr):
    # diff_engine may already hold its loaded dependency as a global.
    for value in list(vars(diff_engine).values()):
        if isinstance(value, types.ModuleType):
            if getattr(value, "__name__", None) == module_name and hasattr(
                value, required_attr
            ):
                return value
    for value in list(vars(diff_engine).values()):
        if isinstance(value, types.ModuleType) and hasattr(value, required_attr):
            if module_name.split("_")[-1] in (getattr(value, "__name__", "") or ""):
                return value
    return None


def _candidate_roots():
    roots = []

    def add_chain(start):
        try:
            start = Path(start).resolve()
        except Exception:
            return
        for p in [start] + list(start.parents):
            if p not in roots:
                roots.append(p)

    module_file = getattr(diff_engine, "__file__", None)
    if module_file:
        add_chain(Path(module_file).parent)
    add_chain(Path(__file__).parent)
    add_chain(Path.cwd())
    for entry in sys.path:
        if entry:
            add_chain(entry)
    return roots


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for root in _candidate_roots():
        bases = []
        if root.name == "gen":
            bases.append(root / slug)
        bases.append(root / "gen" / slug)
        bases.append(root / slug)
        for base in bases:
            flat = base / (module_name + ".py")
            if flat.is_file():
                return flat.resolve()
            pkg = base / module_name / "__init__.py"
            if pkg.is_file():
                return pkg.resolve()
    return None


def _load_dependency(slug, required_attr):
    module_name = slug.replace("-", "_")
    from_engine = _module_from_engine_globals(module_name, required_attr)
    if from_engine is not None:
        return from_engine
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    path = _dependency_path(slug)
    if path is None:
        pytest.fail("could not locate dependency " + repr(slug))
    return load_module(str(path), module_name)


@pytest.fixture
def deps():
    manifest_types = _load_dependency("manifest-types", "Manifest")
    dialect_core = _load_dependency("dialect-core", "BaseDialect")
    return manifest_types, dialect_core


def _column(mt, name, type_text, meta=None):
    return mt.Column(
        name=name,
        type=type_text,
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta=dict(meta or {}),
        renamed_from=None,
    )


def _node(mt, unique_id, resource_type, package, columns, original_file_path):
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name="orders",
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
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=original_file_path,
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


def test_ac_diff_004_column_type_changes_are_classified(deps):
    mt, dialect_core = deps

    class UpperCaseDialect(dialect_core.BaseDialect):
        def render_type(self, type_text):
            return type_text.upper()

    catalog_node = _node(
        mt,
        "table.core.orders",
        "table",
        None,
        [
            _column(mt, "a", "string(20)", {"physical_type": "VARCHAR(20)"}),
            _column(mt, "b", "decimal(10,2)"),
            _column(mt, "c", "integer"),
            _column(mt, "d", "weird", {"physical_type": "WEIRD"}),
        ],
        None,
    )
    desired_node = _node(
        mt,
        "entity.shop.orders",
        "entity",
        "shop",
        [
            _column(mt, "a", "string(40)"),
            _column(mt, "b", "decimal(8,2)"),
            _column(mt, "c", "integer"),
            _column(mt, "d", "integer"),
        ],
        "models/orders.yml",
    )
    catalog = _manifest(mt, None, [catalog_node])
    manifest = _manifest(mt, "shop", [desired_node])

    dialect = UpperCaseDialect(quoting=False)
    result = diff_engine.diff(
        manifest, catalog, dialect, {"entity.shop.orders": {}}
    )
    changes = list(field(result, "changes"))

    def type_changes(column):
        return [
            ch
            for ch in changes
            if field(ch, "kind") == "alter_column_type"
            and field(ch, "column") == column
        ]

    # a: widening -> safe
    a = type_changes("a")
    assert len(a) == 1, changes
    assert field(a[0], "classification") == "safe"
    assert field(a[0], "unique_id") == "entity.shop.orders"
    a_detail = field(a[0], "detail")
    assert a_detail["change"] == "widening"
    assert a_detail["from_type"] == "VARCHAR(20)"
    assert a_detail["to_type"] == "STRING(40)"

    # b: narrowing -> destructive
    b = type_changes("b")
    assert len(b) == 1, changes
    assert field(b[0], "classification") == "destructive"
    b_detail = field(b[0], "detail")
    assert b_detail["change"] == "narrowing"
    assert b_detail["from_type"] == "DECIMAL(10,2)"
    assert b_detail["to_type"] == "DECIMAL(8,2)"

    # c: identical -> no change at all
    assert [ch for ch in changes if field(ch, "column") == "c"] == []

    # d: unparsable catalog type -> incompatible, destructive
    d = type_changes("d")
    assert len(d) == 1, changes
    assert field(d[0], "classification") == "destructive"
    d_detail = field(d[0], "detail")
    assert d_detail["change"] == "incompatible"
    assert d_detail["from_type"] == "WEIRD"
    assert d_detail["to_type"] == "INTEGER"