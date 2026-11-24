# hotdocs-criterion: sha256:2d8d3758eb1c0e12bbace17f2f810ff49e2dbf1bcd0b1ca8add6f872cbafe833
import importlib.util
import sys
from pathlib import Path

import dialect_postgres


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(dialect_postgres.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _make_node_and_column():
    mt = _load_dependency("manifest-types")
    column = mt.Column(
        name="amount",
        type="decimal(12,2)",
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[column],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )
    return node, column


def test_alter_column_type_uses_type_and_using_cast():
    node, column = _make_node_and_column()
    d = dialect_postgres.dialect()
    result = d.alter_column_type(node, column)
    assert list(result) == [
        "ALTER TABLE core.t ALTER COLUMN amount TYPE DECIMAL(12,2) USING amount::DECIMAL(12,2)"
    ]