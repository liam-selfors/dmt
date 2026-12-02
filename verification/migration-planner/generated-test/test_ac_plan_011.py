# hotdocs-criterion: sha256:c0b16e3956cfb6cf954704721945a503eb91e58585d34a2b32922c4cab24a738
import dataclasses
import importlib.util
import os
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


def _find_gen():
    candidates = []
    try:
        candidates.extend(Path(migration_planner.__file__).resolve().parents)
    except Exception:
        pass
    cwd = Path.cwd().resolve()
    candidates.append(cwd / "gen")
    candidates.extend(p / "gen" for p in cwd.parents)
    env_root = os.environ.get("REPO_ROOT")
    if env_root:
        candidates.insert(0, Path(env_root) / "gen")
    for p in candidates:
        if p.name == "gen" and p.is_dir():
            return p
    return None


def _module_path(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _dep(gen, slug):
    module_name = slug.replace("-", "_")
    path = _module_path(gen, slug) if gen is not None else None
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if path is None:
            return existing
        if f:
            try:
                if Path(f).resolve() == path.resolve():
                    return existing
            except OSError:
                pass
    assert path is not None, "cannot locate dependency " + slug
    return load_module(str(path), module_name)


_CACHE = {}


def _deps():
    if not _CACHE:
        gen = _find_gen()
        _CACHE["gen"] = gen
        _CACHE["repo_root"] = str(gen.parent) if gen is not None else None
        _CACHE["manifest_types"] = _dep(gen, "manifest-types")
        _CACHE["dialect_core"] = _dep(gen, "dialect-core")
    return _CACHE


def _make_dx():
    BaseDialect = _deps()["dialect_core"].BaseDialect
    base_caps = BaseDialect().capabilities
    dx_caps = dataclasses.replace(base_caps, index_blocks_alter=True)

    class Dx(BaseDialect):
        pass

    d = None
    try:
        d = Dx()
        d.capabilities = dx_caps
        if getattr(d.capabilities, "index_blocks_alter", False) is not True:
            d = None
    except Exception:
        d = None
    if d is None:
        class Dx2(BaseDialect):
            @property
            def capabilities(self):
                return dx_caps

            @capabilities.setter
            def capabilities(self, value):
                pass

        d = Dx2()
    assert d.capabilities.index_blocks_alter is True
    assert isinstance(d, BaseDialect)
    return d


def _col(name, type_, physical=None, renamed_from=None):
    return {
        "name": name, "type": type_, "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None,
        "meta": ({"physical_type": physical} if physical else {}),
        "renamed_from": renamed_from,
    }


def _idx(name, cols):
    return {"name": name, "columns": list(cols), "unique": False}


def _node(unique_id, resource_type, package, name, columns, indexes, path):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": None, "unique_keys": [], "foreign_keys": [],
        "checks": [], "indexes": indexes, "physical": {}, "grants": [],
        "renamed_from": None, "original_file_path": path,
    }


def _manifest(project_name, nodes):
    mt = _deps()["manifest_types"]
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def _build():
    catalog = _manifest(None, [
        _node("table.core.orders", "table", None, "orders", [
            _col("id", "integer", "INTEGER"),
            _col("note", "string", "VARCHAR"),
            _col("legacy", "string", "VARCHAR"),
        ], [_idx("ix_note", ["note"]), _idx("ix_old", ["legacy"])], None),
        _node("table.core.items", "table", None, "items", [
            _col("id", "integer", "INTEGER"),
            _col("sku", "string", "VARCHAR"),
        ], [_idx("ix_sku", ["sku"])], None),
    ])
    manifest = _manifest("shop", [
        _node("entity.shop.orders", "entity", "shop", "orders", [
            _col("id", "integer"),
            _col("memo", "string", renamed_from="note"),
        ], [_idx("ix_note", ["memo"]), _idx("ix_new", ["id"])], "models/orders.yml"),
        _node("entity.shop.items", "entity", "shop", "items", [
            _col("id", "integer"),
            _col("sku", "string"),
            _col("qty", "integer"),
        ], [_idx("ix_sku", ["sku"])], "models/items.yml"),
    ])
    return manifest, catalog


def _norm(sql):
    if isinstance(sql, (list, tuple)):
        sql = "\n".join(sql)
    return (sql or "").strip().rstrip(";").strip()


def _nodes(m):
    return field(m, "nodes")


def _expected_sql(dialect, manifest, catalog):
    desired = _nodes(manifest)["entity.shop.orders"]
    cat = _nodes(catalog)["table.core.orders"]
    by_name = {field(i, "name"): i for i in field(desired, "indexes")}
    labels = {}
    labels[_norm(dialect.drop_index(cat, "ix_note"))] = "drop_index ix_note"
    labels[_norm(dialect.drop_index(cat, "ix_old"))] = "drop_index ix_old"
    labels[_norm(dialect.rename_column(cat, "note", "memo"))] = "rename_column note memo"
    labels[_norm(dialect.create_index(desired, by_name["ix_note"]))] = "create_index ix_note"
    labels[_norm(dialect.create_index(desired, by_name["ix_new"]))] = "create_index ix_new"
    labels[_norm(dialect.drop_column(cat, "legacy"))] = "drop_column legacy"
    return labels


def _run(dialect):
    manifest, catalog = _build()
    p = migration_planner.plan(manifest, catalog, dialect, repo_root=_deps()["repo_root"])
    labels = _expected_sql(dialect, manifest, catalog)
    steps = list(field(p, "steps"))
    orders = []
    items = []
    for s in steps:
        rk = field(s, "relation_key")
        if rk == "core.orders":
            sql = _norm(field(s, "sql"))
            label = labels.get(sql, "other " + str(field(s, "kind")) + ": " + sql)
            orders.append((label, field(s, "phase"), s))
        elif rk == "core.items":
            items.append(s)
    return orders, items


def test_dx_index_blocks_alter_drops_and_recreates_indexes():
    orders, items = _run(_make_dx())

    assert [o[0] for o in orders] == [
        "drop_index ix_note",
        "drop_index ix_old",
        "rename_column note memo",
        "create_index ix_note",
        "create_index ix_new",
        "drop_column legacy",
    ], [o[0] for o in orders]

    phases = {o[0]: o[1] for o in orders}
    assert phases["drop_index ix_note"] == "drop_constraint"
    assert phases["drop_index ix_old"] == "drop_constraint"
    assert phases["rename_column note memo"] == "rename"
    assert phases["create_index ix_note"] == "index"
    assert phases["create_index ix_new"] == "index"
    assert phases["drop_column legacy"] == "drop"

    for label, _phase, step in orders:
        if label.startswith("drop_index") or label.startswith("create_index"):
            assert list(field(step, "reasons")) == [], label

    assert len(items) == 1, [field(s, "kind") for s in items]
    assert field(items[0], "kind") == "add_column"


def test_base_dialect_index_steps_come_from_diff():
    BaseDialect = _deps()["dialect_core"].BaseDialect
    orders, _items = _run(BaseDialect())
    labels = [o[0] for o in orders]

    assert "rename_column note memo" in labels, labels
    rename_pos = labels.index("rename_column note memo")
    for i, label in enumerate(labels):
        if label in ("drop_index ix_note", "drop_index ix_old"):
            assert i > rename_pos, labels

    index_labels = [l for l in labels if "index" in l.split(" ")[0] or "INDEX" in l]
    assert sorted(index_labels) == sorted([
        "drop_index ix_note",
        "create_index ix_note",
        "create_index ix_new",
        "drop_index ix_old",
    ]), labels

    for label, phase, step in orders:
        if label in ("drop_index ix_note", "create_index ix_note",
                     "create_index ix_new", "drop_index ix_old"):
            reasons = list(field(step, "reasons"))
            assert reasons, label
            for r in reasons:
                assert field(r, "kind") in ("add_index", "drop_index"), label
        if label == "drop_index ix_old":
            assert phase == "drop", phase