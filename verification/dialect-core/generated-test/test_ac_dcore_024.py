# hotdocs-criterion: sha256:4bdaf292bf7a9837da9f47249017facd1093ab7cca6ddaaebeef7ae4d7738480
import copy
import importlib.util
import sys
from pathlib import Path

import pytest

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_paths():
    starts = []
    try:
        starts.append(Path(dialect_core.__file__).resolve())
    except Exception:
        pass
    try:
        starts.append(Path(__file__).resolve())
    except Exception:
        pass
    try:
        starts.append(Path.cwd().resolve())
    except Exception:
        pass
    seen = []
    for start in starts:
        for p in [start] + list(start.parents):
            base = None
            if p.name == "gen":
                base = p / "manifest-types"
            elif (p / "gen" / "manifest-types").is_dir():
                base = p / "gen" / "manifest-types"
            if base is None:
                continue
            flat = base / "manifest_types.py"
            pkg = base / "manifest_types" / "__init__.py"
            for cand in (flat, pkg):
                if cand.is_file() and cand not in seen:
                    seen.append(cand)
    return seen


_MT = []


def mt():
    if _MT:
        return _MT[0]
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Manifest") and hasattr(existing, "Node"):
        _MT.append(existing)
        return existing
    paths = _candidate_paths()
    assert paths, "manifest-types module not found"
    module = load_module(str(paths[0]), "manifest_types")
    _MT.append(module)
    return module


_PG = []


def pg_class():
    if _PG:
        return _PG[0]

    class Pg(dialect_core.BaseDialect):
        def fold_identifier(self, name):
            return name.lower()

    _PG.append(Pg)
    return Pg


def Pg():
    return pg_class()()


METADATA = {
    "dmt_schema_version": 1,
    "dmt_version": "0.0.0",
    "generated_at": "2026-11-16T10:00:00Z",
    "invocation_id": "test",
}


def col(name):
    return mt().Column(name=name, type="bigint")


def node(unique_id, resource_type, name, columns, indexes=(), package="shop"):
    m = mt()
    return m.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name=name,
        database=None,
        schema="shop",
        columns=[col(c) for c in columns],
        indexes=[m.Index(name=n, columns=list(cs), unique=False) for n, cs in indexes],
        original_file_path=None if resource_type == "table" else "models/shop.yml",
    )


def manifest(nodes, project_name="shop"):
    return mt().Manifest(
        metadata=dict(METADATA),
        project_name=project_name,
        target_name="dev" if project_name else None,
        adapter_type="postgres" if project_name else None,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(n, "unique_id"): n for n in nodes},
    )


def catalog(nodes):
    return manifest(nodes, project_name=None)


def desired():
    return manifest([
        node("entity.shop.customer", "entity", "Customer", ["id", "email", "Phone"],
             indexes=[("ix_email", ["email"])]),
        node("entity.shop.orders", "entity", "Orders", ["id", "Email"]),
    ])


def find_node(m, name):
    matches = [n for n in field(m, "nodes").values() if field(n, "name").lower() == name.lower()]
    assert len(matches) == 1, matches
    return matches[0]


def col_names(n):
    return [field(c, "name") for c in field(n, "columns")]


def test_align_names_respells_to_catalog():
    cat = catalog([
        node("table.shop.Customer", "table", "Customer", ["id", "Email"],
             indexes=[("Ix_Email", ["Email"])], package=None),
        node("table.shop.orders", "table", "orders", ["id"], package=None),
    ])
    given = desired()
    snapshot = copy.deepcopy(given)
    dialect = Pg()

    result = dialect_core.align_names(given, cat, dialect)
    out_manifest, out_dialect = result

    assert out_manifest is not given
    assert given == snapshot

    names = sorted(field(n, "name") for n in field(out_manifest, "nodes").values())
    assert names == sorted(["Customer", "orders"])

    customer = find_node(out_manifest, "Customer")
    assert field(customer, "name") == "Customer"
    assert col_names(customer) == ["id", "Email", "Phone"]
    idx = field(customer, "indexes")
    assert len(idx) == 1
    assert field(idx[0], "name") == "Ix_Email"
    assert list(field(idx[0], "columns")) == ["Email"]

    orders = find_node(out_manifest, "orders")
    assert field(orders, "name") == "orders"
    assert col_names(orders) == ["id", "email"]

    for name in ["Customer", "Email", "Ix_Email"]:
        assert out_dialect.quote_identifier(name) == '"' + name + '"'
    for name in ["shop", "id", "orders", "Orders", "Phone", "email", "customer",
                 "ix_email", "CUSTOMER", "EMAIL"]:
        assert dialect.quote_identifier(name) == name
        assert out_dialect.quote_identifier(name) == name
    for name in ["Customer", "Email", "Ix_Email"]:
        assert dialect.quote_identifier(name) == name


def test_align_names_no_fold_difference_returns_given_objects():
    cat = catalog([
        node("table.shop.customer", "table", "customer", ["id", "email"],
             indexes=[("ix_email", ["email"])], package=None),
        node("table.shop.orders", "table", "orders", ["id"], package=None),
    ])
    given = desired()
    dialect = Pg()
    out_manifest, out_dialect = dialect_core.align_names(given, cat, dialect)
    assert out_manifest is given
    assert out_dialect is dialect


def _clash_catalog():
    return catalog([
        node("table.shop.Customer", "table", "Customer", ["id", "Email", "EMAIL"], package=None),
    ])


def test_align_names_exact_match_wins_among_case_variants():
    given = manifest([node("entity.shop.customer", "entity", "Customer", ["id", "EMAIL"])])
    out_manifest, _ = dialect_core.align_names(given, _clash_catalog(), Pg())
    customer = find_node(out_manifest, "Customer")
    assert col_names(customer) == ["id", "EMAIL"]


def test_align_names_ambiguous_case_insensitive_match_raises():
    given = manifest([node("entity.shop.customer", "entity", "Customer", ["id", "email"])])
    with pytest.raises(ValueError) as exc:
        dialect_core.align_names(given, _clash_catalog(), Pg())
    message = str(exc.value)
    assert "Email" in message
    assert "EMAIL" in message