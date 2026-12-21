# hotdocs-criterion: sha256:d85eb8c1c81682c6bf9b5b0f1d2db1f955f4e599bba12764d7062a1a2f21d6bf
import importlib.util
import sys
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


def test_ac_diff_005_column_and_table_alterations_and_identity_warning():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    dialect = dc.BaseDialect()
    caps = dialect.capabilities
    assert field(caps, "comments") is True

    # Catalog side
    cat_x = mt.Column(
        name="x",
        type="string",
        nullable=True,
        default="'a'",
        identity=False,
        description="",
        meta={"physical_type": "VARCHAR"},
    )
    cat_y = mt.Column(
        name="y",
        type="bigint",
        nullable=True,
        default=None,
        identity=False,
        description="",
        meta={"physical_type": "BIGINT"},
    )
    cat_node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        description="T",
        columns=[cat_x, cat_y],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": cat_node},
    )

    # Desired side
    des_x = mt.Column(
        name="x",
        type="string",
        nullable=False,
        default="'A'",
        identity=False,
        description="X col",
    )
    des_y = mt.Column(
        name="y",
        type="bigint",
        nullable=True,
        default=None,
        identity=True,
        description="",
    )
    ent = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        description="T2",
        columns=[des_x, des_y],
        original_file_path="models/t.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": ent},
    )

    modes = {"entity.shop.t": {}}
    repo_root = str(_gen_dir().parent)

    result = diff_engine.diff(manifest, catalog, dialect, modes, previous=None, repo_root=repo_root)

    changes = list(field(result, "changes"))
    warnings = list(field(result, "warnings"))
    kinds = [field(c, "kind") for c in changes]

    nullable_changes = [c for c in changes if field(c, "kind") == "alter_column_nullable"]
    assert len(nullable_changes) == 1, kinds
    nc = nullable_changes[0]
    assert field(nc, "column") == "x"
    assert field(field(nc, "detail"), "nullable") is False

    col_comment = [c for c in changes if field(c, "kind") == "alter_column_comment"]
    assert len(col_comment) == 1, kinds
    assert field(col_comment[0], "column") == "x"

    table_comment = [c for c in changes if field(c, "kind") == "alter_table_comment"]
    assert len(table_comment) == 1, kinds

    assert "alter_column_default" not in kinds, kinds

    assert "cannot change identity of core.t.y" in warnings, warnings