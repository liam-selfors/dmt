# hotdocs-criterion: sha256:69c75d8d8deaec94ebf1bfc664bf784dea3ee7f701cb85d317004d3ea2275e39
"""AC-DIFF-001: an entity with renamed_from matches the catalog table of its old
name and gets rename_table; an unmatched entity gets create_table only."""

import copy
import dataclasses
import importlib.util
import os
import sys
import types
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_gen_dirs():
    dirs = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            dirs.append(p)
    for p in here.parents:
        g = p / "gen"
        if g.is_dir() and g not in dirs:
            dirs.append(g)
    cwd_gen = Path(os.getcwd()).resolve() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in dirs:
        dirs.append(cwd_gen)
    test_here = Path(__file__).resolve()
    for p in test_here.parents:
        g = p if p.name == "gen" else p / "gen"
        if g.is_dir() and g not in dirs:
            dirs.append(g)
    return dirs


def _module_from_diff_engine(module_name, required_attr):
    # Prefer the very module object the component under test uses.
    for value in list(vars(diff_engine).values()):
        if isinstance(value, types.ModuleType) and hasattr(value, required_attr):
            vname = getattr(value, "__name__", "") or ""
            vfile = getattr(value, "__file__", "") or ""
            if module_name in vname or module_name in vfile.replace("-", "_"):
                return value
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    return None


def _dep(slug, required_attr):
    module_name = slug.replace("-", "_")
    found = _module_from_diff_engine(module_name, required_attr)
    if found is not None:
        return found
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            return load_module(str(path), module_name)
    raise AssertionError("cannot locate dependency " + slug)


def _shared_capabilities(dc):
    caps = getattr(dc.BaseDialect, "capabilities", None)
    if caps is None or not dataclasses.is_dataclass(caps):
        caps = dc.BaseDialect().capabilities
    return caps


def _make_dialect_class(dc):
    shared = _shared_capabilities(dc)

    class DuckDBLikeDialect(dc.BaseDialect):
        name = "duckdb"
        variant = None
        capabilities = dataclasses.replace(shared, dialect="duckdb")

        def quote_identifier(self, name):
            return name

        def fold_identifier(self, name):
            return name

        def stored_name(self, name):
            return name

    return DuckDBLikeDialect


def test_ac_diff_001_rename_table_and_create_table():
    mt = _dep("manifest-types", "Manifest")
    dc = _dep("dialect-core", "BaseDialect")

    shared_before = copy.deepcopy(_shared_capabilities(dc))

    def col(name, type_text="integer"):
        return mt.Column(name=name, type=type_text)

    def entity(name, columns, renamed_from=None):
        return mt.Node(
            unique_id="entity.shop." + name,
            resource_type="entity",
            package="shop",
            name=name,
            database=None,
            schema="core",
            columns=columns,
            renamed_from=renamed_from,
            original_file_path="models/" + name + ".yml",
        )

    def table(name, columns):
        return mt.Node(
            unique_id="table.core." + name,
            resource_type="table",
            package=None,
            name=name,
            database=None,
            schema="core",
            columns=columns,
            original_file_path=None,
        )

    def manifest_of(nodes, project_name):
        return mt.Manifest(
            metadata=mt.new_metadata(),
            project_name=project_name,
            target_name="dev",
            adapter_type="duckdb",
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes={n.unique_id: n for n in nodes},
        )

    customer = entity(
        "customer",
        [col("customer_id"), col("name", "string(20)")],
        renamed_from="client",
    )
    orders = entity("orders", [col("order_id"), col("amount")])
    manifest = manifest_of([customer, orders], "shop")

    client = table("client", [col("customer_id"), col("name", "string(20)")])
    catalog = manifest_of([client], None)

    DuckDBLikeDialect = _make_dialect_class(dc)
    dialect = DuckDBLikeDialect()
    modes = {"entity.shop.customer": {}, "entity.shop.orders": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    summary = [
        (field(c, "kind"), field(c, "unique_id"), field(c, "relation_key"))
        for c in changes
    ]
    assert summary == [
        ("rename_table", "entity.shop.customer", "core.customer"),
        ("create_table", "entity.shop.orders", "core.orders"),
    ], summary

    rename, create = changes
    assert dict(field(rename, "detail")) == {"from": "client", "to": "customer"}
    assert field(rename, "classification") == "safe"
    assert field(rename, "column") is None
    assert dict(field(create, "detail")) == {}
    assert field(create, "classification") == "additive"
    assert field(create, "column") is None

    # No column changes for customer (its columns equal client's).
    assert not [
        c
        for c in changes
        if field(c, "relation_key") == "core.customer"
        and field(c, "column") is not None
    ]

    # The shared Capabilities object is untouched.
    assert _shared_capabilities(dc) == shared_before
    assert dialect.capabilities.dialect == dialect.name == "duckdb"