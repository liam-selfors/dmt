# hotdocs-criterion: sha256:094b9ccd210cf1e7624d131ead683181bc685e702393c74a0548b9ca4e068b86
import importlib.util
import os
import re
import sys
from pathlib import Path

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.samefile(existing.__file__, str(path)):
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _build():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    class UpperDialect(dc.BaseDialect):
        def render_type(self, type_text):
            return type_text.upper()

        def normalize_physical(self, text):
            t = re.sub(r"\s+", " ", text.strip().upper())
            t = re.sub(r"\s*([(),])\s*", r"\1", t)
            return t

    dialect = UpperDialect(quoting=False)

    def metadata():
        return {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test"}

    desired_cols = [
        mt.Column(name="a", type="string(40)"),
        mt.Column(name="b", type="decimal(8,2)"),
        mt.Column(name="c", type="integer"),
        mt.Column(name="d", type="integer"),
    ]
    entity = mt.Node(
        unique_id="entity.shop.orders", resource_type="entity", package="shop",
        name="orders", schema="core", columns=desired_cols,
        original_file_path="models/orders.yml",
    )
    manifest = mt.Manifest(
        metadata=metadata(), project_name="shop", target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.orders": entity},
    )

    catalog_cols = [
        mt.Column(name="a", type="string(20)", meta={"physical_type": "VARCHAR(20)"}),
        mt.Column(name="b", type="decimal(10,2)"),
        mt.Column(name="c", type="integer"),
        mt.Column(name="d", type="weird", meta={"physical_type": "WEIRD"}),
    ]
    table = mt.Node(
        unique_id="table.core.orders", resource_type="table", package=None,
        name="orders", schema="core", columns=catalog_cols,
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=metadata(), project_name=None, target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.orders": table},
    )
    return manifest, catalog, dialect


def test_ac_diff_004_type_change_classification():
    manifest, catalog, dialect = _build()
    result = diff_engine.diff(manifest, catalog, dialect, {"entity.shop.orders": {}})
    changes = list(field(result, "changes"))

    def for_column(name):
        return [c for c in changes if field(c, "column") == name]

    def single_type_change(name):
        cs = [c for c in for_column(name) if field(c, "kind") == "alter_column_type"]
        assert len(cs) == 1, (name, changes)
        return cs[0]

    a = single_type_change("a")
    assert field(a, "classification") == "safe"
    assert field(a, "detail")["change"] == "widening"
    assert field(a, "detail")["from_type"] == "VARCHAR(20)"
    assert field(a, "detail")["to_type"] == "STRING(40)"

    b = single_type_change("b")
    assert field(b, "classification") == "destructive"
    assert field(b, "detail")["change"] == "narrowing"
    assert field(b, "detail")["from_type"] == "DECIMAL(10,2)"
    assert field(b, "detail")["to_type"] == "DECIMAL(8,2)"

    assert for_column("c") == [], changes

    d = single_type_change("d")
    assert field(d, "classification") == "destructive"
    assert field(d, "detail")["change"] == "incompatible"
    assert field(d, "detail")["from_type"] == "WEIRD"
    assert field(d, "detail")["to_type"] == "INTEGER"