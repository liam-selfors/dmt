# hotdocs-criterion: sha256:e7c049760e797971f5ce245c32143db1b19c3d148fb7fdd00364e0803a17e0a9
import copy
import dataclasses
import importlib.util
import os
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


def _has_all(mod, attr_names):
    try:
        return all(hasattr(mod, a) for a in attr_names)
    except Exception:
        return False


def _from_target(attr_names):
    for value in list(vars(diff_engine).values()):
        if isinstance(value, types.ModuleType) and _has_all(value, attr_names):
            return value
        if isinstance(value, type):
            mod = sys.modules.get(getattr(value, "__module__", None) or "")
            if mod is not None and mod is not diff_engine and _has_all(mod, attr_names):
                return mod
    return None


def _from_sys_modules(module_name, attr_names):
    mod = sys.modules.get(module_name)
    if mod is not None and _has_all(mod, attr_names):
        return mod
    for mod in list(sys.modules.values()):
        if isinstance(mod, types.ModuleType) and mod is not diff_engine \
                and _has_all(mod, attr_names):
            return mod
    return None


def _candidate_dirs(slug):
    dirs = []
    roots = []
    try:
        here = Path(diff_engine.__file__).resolve()
        dirs.append(here.parent.parent / slug)
        for p in here.parents:
            roots.append(p)
    except Exception:
        pass
    for start in (os.getcwd(), __file__):
        try:
            sp = Path(start).resolve()
            roots.extend([sp] + list(sp.parents))
        except Exception:
            pass
    for entry in sys.path:
        try:
            ep = Path(entry or os.getcwd()).resolve()
            dirs.append(ep / slug)
            dirs.append(ep.parent / slug)
            roots.append(ep)
        except Exception:
            pass
    for r in roots:
        dirs.append(r / "gen" / slug)
        if r.name == "gen":
            dirs.append(r / slug)
    out = []
    for d in dirs:
        if d not in out:
            out.append(d)
    return out


def _from_files(slug, module_name, attr_names):
    for base in _candidate_dirs(slug):
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if not path.is_file():
            continue
        path = path.resolve()
        existing = sys.modules.get(module_name)
        if existing is not None:
            ef = getattr(existing, "__file__", None)
            if ef and Path(ef).resolve() == path:
                return existing
        mod = load_module(str(path), module_name)
        if _has_all(mod, attr_names):
            return mod
    return None


def _trigger_target_loading():
    try:
        diff_engine.diff(None, None, None, {})
    except Exception:
        pass


def load_dep(slug, attr_names):
    module_name = slug.replace("-", "_")
    for attempt in range(2):
        found = _from_target(attr_names)
        if found is not None:
            return found
        found = _from_sys_modules(module_name, attr_names)
        if found is not None:
            return found
        found = _from_files(slug, module_name, attr_names)
        if found is not None:
            return found
        if attempt == 0:
            _trigger_target_loading()
    pytest.fail("could not locate dependency " + slug)


@pytest.fixture
def mt():
    return load_dep("manifest-types",
                    ["Manifest", "Node", "ForeignKey", "Column", "new_metadata"])


@pytest.fixture
def dc():
    return load_dep("dialect-core", ["BaseDialect", "Capabilities"])


def col(mt, name, type_text="bigint", nullable=False, catalog=False):
    meta = {"physical_type": type_text.upper()} if catalog else {}
    return mt.Column(
        name=name,
        type=type_text,
        nullable=nullable,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta=meta,
        renamed_from=None,
    )


def make_node(mt, unique_id, resource_type, package, name, columns,
              foreign_keys, original_file_path):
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
        foreign_keys=foreign_keys,
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=original_file_path,
    )


def fk(mt, name, columns, ref_unique_id, referenced_columns, enforcement):
    return mt.ForeignKey(
        name=name,
        columns=columns,
        ref_unique_id=ref_unique_id,
        referenced_columns=referenced_columns,
        on_delete="no_action",
        on_update="no_action",
        cardinality="many_to_one",
        optional=False,
        enforcement=enforcement,
    )


def build_inputs(mt):
    desired_orders = make_node(
        mt, "entity.shop.orders", "entity", "shop", "orders",
        [col(mt, "id"), col(mt, "customer_id"), col(mt, "region_id")],
        [fk(mt, "fk_orders_customer", ["customer_id"], "entity.shop.customer",
            ["id"], "test")],
        "models/orders.yml",
    )
    desired_customer = make_node(
        mt, "entity.shop.customer", "entity", "shop", "customer",
        [col(mt, "id")], [], "models/customer.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.orders": desired_orders,
            "entity.shop.customer": desired_customer,
        },
    )

    cat_orders = make_node(
        mt, "table.core.orders", "table", None, "orders",
        [col(mt, "id", catalog=True), col(mt, "customer_id", catalog=True),
         col(mt, "region_id", catalog=True)],
        [
            fk(mt, "orders_customer_id_fkey", ["customer_id"],
               "table.core.customer", ["id"], "auto"),
            fk(mt, "stray_fk", ["region_id"], "table.core.region", ["id"],
               "auto"),
        ],
        None,
    )
    cat_customer = make_node(
        mt, "table.core.customer", "table", None, "customer",
        [col(mt, "id", catalog=True)], [], None,
    )
    cat_region = make_node(
        mt, "table.core.region", "table", None, "region",
        [col(mt, "id", catalog=True)], [], None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "table.core.orders": cat_orders,
            "table.core.customer": cat_customer,
            "table.core.region": cat_region,
        },
    )
    modes = {
        "entity.shop.orders": {"fk_orders_customer": "test"},
        "entity.shop.customer": {},
    }
    return manifest, catalog, modes


def make_dialect(dc, drop_constraint):
    dialect = dc.BaseDialect()
    caps = dialect.capabilities
    if dataclasses.is_dataclass(caps):
        new_caps = dataclasses.replace(caps, drop_constraint=drop_constraint)
    elif isinstance(caps, dict):
        new_caps = copy.deepcopy(caps)
        new_caps["drop_constraint"] = drop_constraint
    else:
        new_caps = copy.copy(caps)
        setattr(new_caps, "drop_constraint", drop_constraint)
    try:
        dialect.capabilities = new_caps
    except AttributeError:
        object.__setattr__(dialect, "capabilities", new_caps)
    return dialect


def changes_of(change_set, kind):
    return [c for c in field(change_set, "changes") if field(c, "kind") == kind]


def drop_names(change_set):
    return [field(field(c, "detail"), "name")
            for c in changes_of(change_set, "drop_constraint")]


def test_ac_diff_014_test_mode_fk_kept_without_drop_constraint(mt, dc):
    manifest, catalog, modes = build_inputs(mt)
    result = diff_engine.diff(manifest, catalog, make_dialect(dc, False), modes)

    names = drop_names(result)
    assert names == ["stray_fk"], names
    assert changes_of(result, "add_constraint") == []


def test_ac_diff_014_test_mode_fk_dropped_with_drop_constraint(mt, dc):
    manifest, catalog, modes = build_inputs(mt)
    result = diff_engine.diff(manifest, catalog, make_dialect(dc, True), modes)

    names = drop_names(result)
    assert "orders_customer_id_fkey" in names, names
    assert "stray_fk" in names, names