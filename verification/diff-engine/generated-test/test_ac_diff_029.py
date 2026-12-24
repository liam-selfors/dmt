# hotdocs-criterion: sha256:41a3d3098e71c10335bd0af6b702a9519460db9461b9b06bbdc21019dd8e1912
import importlib.util
import os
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


def _gen_dirs():
    candidates = []
    try:
        here = Path(diff_engine.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                candidates.append(p)
            if (p / "gen").is_dir():
                candidates.append(p / "gen")
    except Exception:
        pass
    for base in [Path.cwd()] + list(Path.cwd().resolve().parents):
        if (base / "gen").is_dir():
            candidates.append(base / "gen")
    try:
        for p in Path(__file__).resolve().parents:
            if (p / "gen").is_dir():
                candidates.append(p / "gen")
    except Exception:
        pass
    return candidates


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            path = flat
        elif pkg.is_file():
            path = pkg
        else:
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing
        return load_module(str(path), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


CATALOG_DEFAULTS = [
    "0",
    "'-3'",
    "1.50",
    "0.0000001",
    "'1000'",
    "12345678901234567890123456789012345678",
    "0.3",
    "'10'",
]

DESIRED_DEFAULTS = [
    "0",
    "-3",
    "1.5",
    "1e-7",
    "1E+3",
    "12345678901234567890123456789012345678",
    "0.30000000000000004",
    "'10'",
]

TYPES = [
    "integer",
    "integer",
    "decimal(38,10)",
    "decimal(38,10)",
    "integer",
    "decimal(38,0)",
    "decimal(38,20)",
    "string",
]


def _manifest(mt, project_name, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _column(mt, **kwargs):
    extra = {}
    for key in ("default_sql", "default_printed"):
        if key in kwargs:
            extra[key] = kwargs.pop(key)
    try:
        return mt.Column(**kwargs, **extra)
    except TypeError:
        col = mt.Column(**kwargs)
        for k, v in extra.items():
            setattr(col, k, v)
        return col


def test_ac_diff_029_numeric_defaults_compare_as_decimals():
    mt = load_dependency("manifest-types")
    dc = load_dependency("dialect-core")
    dialect = dc.BaseDialect()

    desired_columns = []
    catalog_columns = []
    for i in range(8):
        name = "c" + str(i + 1)
        type_text = TYPES[i]
        desired_columns.append(
            _column(
                mt,
                name=name,
                type=type_text,
                nullable=True,
                default=DESIRED_DEFAULTS[i],
                identity=False,
                default_sql=False,
            )
        )
        physical = dialect.normalize_physical(dialect.render_type(type_text))
        catalog_columns.append(
            _column(
                mt,
                name=name,
                type=type_text,
                nullable=True,
                default=CATALOG_DEFAULTS[i],
                identity=False,
                meta={"physical_type": physical},
                default_printed=CATALOG_DEFAULTS[i],
            )
        )

    desired_node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=desired_columns,
        original_file_path="models/t.yml",
    )
    catalog_node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=catalog_columns,
        original_file_path=None,
    )

    manifest = _manifest(mt, "shop", {"entity.shop.t": desired_node})
    catalog = _manifest(mt, None, {"table.core.t": catalog_node})

    result = diff_engine.diff(manifest, catalog, dialect, {"entity.shop.t": {}})

    changes = field(result, "changes")
    default_changes = [c for c in changes if field(c, "kind") == "alter_column_default"]
    assert len(default_changes) == 1, [
        (field(c, "kind"), field(c, "column")) for c in changes
    ]
    assert field(default_changes[0], "column") == "c7"