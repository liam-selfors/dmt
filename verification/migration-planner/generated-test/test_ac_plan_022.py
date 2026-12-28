# hotdocs-criterion: sha256:be475812b2d151ad4d78b282b59940d327ef766c5887848d6948b4f76c052169
import importlib.util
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


def _candidate_roots():
    roots = []
    here = Path(migration_planner.__file__).resolve()
    for p in here.parents:
        roots.append(p)
    cwd = Path(os.getcwd()).resolve()
    roots.append(cwd)
    for p in cwd.parents:
        roots.append(p)
    return roots


def _find_path(slug):
    module_name = slug.replace("-", "_")
    for root in _candidate_roots():
        for base in (root / "gen" / slug, root / slug):
            flat = base / (module_name + ".py")
            if flat.is_file():
                return flat
            pkg = base / module_name / "__init__.py"
            if pkg.is_file():
                return pkg
    return None


def _dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    path = _find_path(slug)
    assert path is not None, "cannot locate dependency " + slug
    return load_module(str(path), module_name)


def _col(mt, name):
    return mt.Column(name=name, type="integer")


def _fk(mt, name, columns, ref_uid, ref_cols):
    return mt.ForeignKey(
        name=name,
        columns=columns,
        ref_unique_id=ref_uid,
        referenced_columns=ref_cols,
        enforcement="native",
    )


def _entity(mt, name, columns, fks):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        schema="core",
        columns=[_col(mt, c) for c in columns],
        foreign_keys=fks,
        original_file_path="models/" + name + ".yml",
    )


def _manifest(mt, nodes, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_ac_plan_022_cyclic_foreign_keys_each_declared_once():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    orders = _entity(
        mt,
        "orders",
        ["id", "parent_id", "item_id"],
        [
            _fk(mt, "fk_self", ["parent_id"], "entity.shop.orders", ["id"]),
            _fk(mt, "fk_item", ["item_id"], "entity.shop.item", ["id"]),
        ],
    )
    item = _entity(
        mt,
        "item",
        ["id", "order_id"],
        [_fk(mt, "fk_order", ["order_id"], "entity.shop.orders", ["id"])],
    )
    manifest = _manifest(
        mt, {"entity.shop.orders": orders, "entity.shop.item": item}, "shop"
    )
    catalog = _manifest(mt, {}, None)

    p = migration_planner.plan(manifest, catalog, dc.BaseDialect())
    steps = field(p, "steps")
    sqls = [field(s, "sql") or "" for s in steps]

    for name in ("fk_self", "fk_item", "fk_order"):
        pattern = re.compile(
            r"\bCONSTRAINT\s+\"?" + re.escape(name) + r"\"?\s+FOREIGN\s+KEY\b",
            re.IGNORECASE,
        )
        declaring = [sql for sql in sqls if pattern.search(sql)]
        assert len(declaring) == 1, (name, sqls)
        assert len(pattern.findall(declaring[0])) == 1, (name, declaring[0])