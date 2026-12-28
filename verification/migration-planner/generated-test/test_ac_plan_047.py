# hotdocs-criterion: sha256:7b33433f5a11886171c322449273efe4ada25f5c2d3c8a0ad33f7748ab573531
import dataclasses
import importlib.util
import sys
from pathlib import Path

import pytest

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    for p in Path(migration_planner.__file__).resolve().parents:
        if p.name == "gen":
            return p
    for p in [Path.cwd().resolve()] + list(Path.cwd().resolve().parents):
        if (p / "gen").is_dir():
            return p / "gen"
    raise RuntimeError("no gen directory found")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_pg(dialect_core):
    BaseDialect = dialect_core.BaseDialect
    base_caps = BaseDialect().capabilities
    pg_caps = dataclasses.replace(base_caps, dialect="postgres", indexes=True)

    class Pg(BaseDialect):
        name = "postgres"
        variant = None
        capabilities = pg_caps

        def fold_identifier(self, name):
            return name.lower()

        def create_extension(self, name, schema):
            return ["CREATE EXTENSION IF NOT EXISTS " + name + (" SCHEMA " + schema if schema else "")]

        def create_index(self, n, i):
            pg = getattr(i, "postgres", None)
            opclasses = (pg or {}).get("opclass") or []
            parts = []
            for idx, col in enumerate(i.columns):
                text = self.quote_identifier(col)
                if idx < len(opclasses) and opclasses[idx]:
                    text = text + " " + opclasses[idx]
                parts.append(text)
            method = (pg or {}).get("method")
            using = (" USING " + method) if method else ""
            return [
                "CREATE " + ("UNIQUE " if i.unique else "") + "INDEX "
                + self.quote_identifier(i.name) + " ON " + self.relation(n)
                + using + " (" + ", ".join(parts) + ")"
            ]

    return Pg()


def _manifest(mt):
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="label", type="string"),
        ],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="native"),
        indexes=[
            mt.Index(
                name="ix_l",
                columns=["label"],
                unique=False,
                postgres={"method": "gin", "opclass": ["gin_trgm_ops"]},
            )
        ],
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": node},
        api=None,
        platform={"postgres": {"extensions": []}},
    )


def _catalog(mt):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
        api=None,
        platform={
            "postgres": {
                "extensions": [],
                "opclasses": [
                    {"name": "gin_trgm_ops", "schema": "ext", "method": "gist", "is_visible": True}
                ],
                "schemas": ["core", "ext"],
            }
        },
    )


def test_ac_plan_047_opclass_for_other_method_is_not_found():
    mt = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")
    dialect = _make_pg(dialect_core)
    with pytest.raises(migration_planner.PlanError) as excinfo:
        migration_planner.plan(_manifest(mt), _catalog(mt), dialect)
    expected = "operator class gin_trgm_ops for method gin of index ix_l was not found"
    err = excinfo.value
    assert expected in str(err)
    messages = field(err, "messages")
    assert any(expected in m for m in messages)