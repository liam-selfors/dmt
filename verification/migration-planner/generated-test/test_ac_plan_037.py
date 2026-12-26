# hotdocs-criterion: sha256:8a1418c64cf292d8b50a88f8659736db41524ad6e4d25c7c69f7f146a6248773
"""AC-PLAN-037: R-PLAN-020 resolves PostgreSQL index opclasses against the catalog."""

import importlib.util
import sys
from pathlib import Path

import pytest

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    here = Path(migration_planner.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return p
    raise RuntimeError("no gen directory above " + str(here))


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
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


_CACHE = {}


def _mt():
    if "mt" not in _CACHE:
        _CACHE["mt"] = _dependency("manifest-types")
    return _CACHE["mt"]


def _dc():
    if "dc" not in _CACHE:
        _CACHE["dc"] = _dependency("dialect-core")
    return _CACHE["dc"]


def _opt(value, name, default=None):
    if value is None:
        return default
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _pg_class():
    if "pg" in _CACHE:
        return _CACHE["pg"]
    base = _dc().BaseDialect

    class Pg(base):
        """A BaseDialect named postgres whose create_index renders method and opclasses."""

        def _qualified(self, text):
            return ".".join(self.quote_identifier(part) for part in str(text).split("."))

        def create_index(self, n, i):
            cols = list(_opt(i, "columns", []) or [])
            pg = _opt(i, "postgres")
            method = _opt(pg, "method")
            opclasses = list(_opt(pg, "opclass", []) or [])
            items = []
            for pos, col in enumerate(cols):
                item = self.quote_identifier(col)
                oc = opclasses[pos] if pos < len(opclasses) else None
                if oc:
                    item = item + " " + self._qualified(oc)
                items.append(item)
            sql = "CREATE "
            if _opt(i, "unique", False):
                sql = sql + "UNIQUE "
            sql = sql + "INDEX " + self.quote_identifier(_opt(i, "name")) + " ON " + self.relation(n)
            if method:
                sql = sql + " USING " + self.quote_identifier(method)
            sql = sql + " (" + ", ".join(items) + ")"
            return [sql]

        def create_extension(self, *args, **kwargs):
            ext = args[0] if args else kwargs.get("extension", kwargs.get("name"))
            if isinstance(ext, str):
                ext_name = ext
                schema = args[1] if len(args) > 1 else kwargs.get("schema")
            else:
                ext_name = _opt(ext, "name")
                schema = _opt(ext, "schema")
            sql = "CREATE EXTENSION IF NOT EXISTS " + self.quote_identifier(ext_name)
            if schema:
                sql = sql + " SCHEMA " + self.quote_identifier(schema)
            return [sql]

    _CACHE["pg"] = Pg
    return Pg


def _dialect():
    d = _pg_class()()
    try:
        d.name = "postgres"
    except Exception:
        pass
    return d


def _column(name, type_text, nullable):
    return {"name": name, "type": type_text, "nullable": nullable, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None}


def _manifest(opclass="gin_trgm_ops", extensions=None):
    mt = _mt()
    node = {
        "unique_id": "entity.shop.t", "resource_type": "entity", "package": "shop",
        "name": "t", "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [_column("id", "bigint", False), _column("label", "string", True)],
        "primary_key": {"name": "pk_t", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [], "foreign_keys": [], "checks": [],
        "indexes": [{"name": "ix_l", "columns": ["label"], "unique": False,
                     "postgres": {"method": "gin", "opclass": [opclass]}}],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/t.yml",
    }
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.t": node},
        "platform": {"postgres": {"extensions": list(extensions or [])}},
    }
    return mt.manifest_from_dict(d)


def _catalog(opclasses=None, no_platform=False):
    mt = _mt()
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    }
    if not no_platform:
        d["platform"] = {"postgres": {"extensions": [], "opclasses": list(opclasses or [])}}
    return mt.manifest_from_dict(d)


def _oc(schema, visible):
    return {"name": "gin_trgm_ops", "schema": schema, "method": "gin", "is_visible": visible}


def _index_sql(p):
    sqls = [field(s, "sql") for s in field(p, "steps")]
    found = [s for s in sqls if s and "INDEX" in s and "ix_l" in s]
    assert found, "no create_index SQL for ix_l in plan steps: " + repr(sqls)
    return "\n".join(found)


def _plan(manifest, catalog):
    return migration_planner.plan(manifest, catalog, _dialect())


def test_single_invisible_opclass_is_schema_qualified():
    p = _plan(_manifest(), _catalog([_oc("ext", False)]))
    assert "ext.gin_trgm_ops" in _index_sql(p)


def test_visible_opclass_stays_bare():
    p = _plan(_manifest(), _catalog([_oc("ext", True)]))
    assert "(label gin_trgm_ops)" in _index_sql(p)


def test_several_invisible_opclasses_raise():
    with pytest.raises(migration_planner.PlanError) as exc:
        _plan(_manifest(), _catalog([_oc("a", False), _oc("b", False)]))
    text = str(exc.value)
    assert "a.gin_trgm_ops" in text
    assert "b.gin_trgm_ops" in text


def test_not_found_one_declared_schema_qualifies():
    m = _manifest(extensions=[{"name": "pg_trgm", "schema": "ext"}])
    p = _plan(m, _catalog([]))
    assert "ext.gin_trgm_ops" in _index_sql(p)


def test_not_found_declared_extensions_in_different_schemas_raise():
    exts = [{"name": "btree_gin", "schema": None}, {"name": "pg_trgm", "schema": "ext"}]
    with pytest.raises(migration_planner.PlanError) as exc:
        _plan(_manifest(extensions=exts), _catalog([]))
    text = str(exc.value)
    assert "the declared extensions go into different schemas" in text
    assert "such as ext.gin_trgm_ops" in text


def test_qualified_opclass_stays_as_written_with_mixed_declared_schemas():
    exts = [{"name": "btree_gin", "schema": None}, {"name": "pg_trgm", "schema": "ext"}]
    p = _plan(_manifest(opclass="ext.gin_trgm_ops", extensions=exts), _catalog([]))
    assert "ext.gin_trgm_ops" in _index_sql(p)


def test_not_found_nothing_declared_raises():
    with pytest.raises(migration_planner.PlanError) as exc:
        _plan(_manifest(), _catalog([]))
    text = str(exc.value)
    assert "was not found" in text
    assert "declare the extension" in text


def test_offline_catalog_leaves_opclass_as_written():
    p = _plan(_manifest(), _catalog(no_platform=True))
    assert "(label gin_trgm_ops)" in _index_sql(p)