# hotdocs-criterion: sha256:7636f69a369210736b55f9f5a78d9872cb2a923898f6f9a012d7851ee721a939
import importlib.util
import inspect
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


def _load_dep(slug):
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


def _postgres_dialect():
    mod = _load_dep("dialect-postgres")
    for name in ("PostgresDialect", "PostgreSQLDialect", "Dialect"):
        cls = getattr(mod, name, None)
        if inspect.isclass(cls):
            try:
                return cls(quoting=False)
            except TypeError:
                return cls()
    candidates = []
    for _, obj in vars(mod).items():
        if (
            inspect.isclass(obj)
            and obj.__module__ == mod.__name__
            and hasattr(obj, "normalize_default")
            and hasattr(obj, "render_default")
        ):
            candidates.append(obj)
    assert candidates, "no postgres dialect class found"
    cls = candidates[-1]
    try:
        return cls(quoting=False)
    except TypeError:
        return cls()


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def test_ac_diff_028_sql_defaults_compared_as_expressions():
    mt = _load_dep("manifest-types")
    dialect = _postgres_dialect()

    cat_cols = [
        mt.Column(name="a", type="uuid", nullable=True, default="gen_random_uuid()"),
        mt.Column(name="b", type="integer", nullable=True, default="(1 + 1)"),
        mt.Column(name="c", type="string", nullable=True, default="lower('X'::text)"),
        mt.Column(name="d", type="boolean", nullable=True, default="true"),
    ]
    cat_node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=cat_cols,
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": cat_node},
    )

    des_cols = [
        mt.Column(name="a", type="uuid", nullable=True, default="GEN_RANDOM_UUID ( )", default_sql=True),
        mt.Column(name="b", type="integer", nullable=True, default="1+1", default_sql=True),
        mt.Column(name="c", type="string", nullable=True, default="lower('X')", default_sql=True),
        mt.Column(name="d", type="boolean", nullable=True, default="true", default_sql=True),
    ]
    ent = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=des_cols,
        original_file_path="models/t.yml",
    )
    manifest = mt.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": ent},
    )

    result = diff_engine.diff(manifest, catalog, dialect, {"entity.shop.t": {}})

    changes = field(result, "changes")
    defaults = [ch for ch in changes if field(ch, "kind") == "alter_column_default"]
    assert len(defaults) == 1, [
        (field(ch, "column"), field(ch, "detail")) for ch in defaults
    ]
    ch = defaults[0]
    assert field(ch, "column") == "c"
    assert dict(field(ch, "detail")) == {
        "from": "lower('X'::text)",
        "to": "lower('X')",
        "sql": True,
    }