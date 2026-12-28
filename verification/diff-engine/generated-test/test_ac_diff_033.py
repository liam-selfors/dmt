# hotdocs-criterion: sha256:e6fbc2c6f76d8e6d2eaeab7e8efbed591bf8e1fce59d98102c38aa1166949b7c
import importlib.util
import sys
from pathlib import Path

import pytest

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dirs():
    dirs = []
    starts = []
    f = getattr(diff_engine, "__file__", None)
    if f:
        starts.append(Path(f).resolve())
    for p in list(getattr(diff_engine, "__path__", []) or []):
        starts.append(Path(p).resolve())
    starts.append(Path.cwd().resolve() / "x")
    starts.append(Path(__file__).resolve())
    for s in starts:
        for parent in s.parents:
            if parent.name == "gen" and parent not in dirs:
                dirs.append(parent)
            cand = parent / "gen"
            if cand.is_dir() and cand not in dirs:
                dirs.append(cand)
    return dirs


def _dep(slug, marker):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, marker):
        return existing
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            existing = sys.modules.get(module_name)
            if existing is not None and getattr(existing, "__file__", None):
                try:
                    if Path(existing.__file__).resolve() == path.resolve():
                        return existing
                except OSError:
                    pass
            return load_module(str(path), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


_CACHE = {}


def mt():
    if "mt" not in _CACHE:
        _CACHE["mt"] = _dep("manifest-types", "Manifest")
    return _CACHE["mt"]


def dc():
    if "dc" not in _CACHE:
        mt()
        _CACHE["dc"] = _dep("dialect-core", "BaseDialect")
    return _CACHE["dc"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def col(name, type_, meta=None):
    return mt().Column(
        name=name,
        type=type_,
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta=dict(meta or {}),
        renamed_from=None,
    )


def node(unique_id, resource_type, package, columns, *, primary_key=None,
         unique_keys=None, foreign_keys=None, checks=None, indexes=None,
         meta=None, original_file_path=None):
    return mt().Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name="product",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta=dict(meta or {}),
        columns=columns,
        primary_key=primary_key,
        unique_keys=list(unique_keys or []),
        foreign_keys=list(foreign_keys or []),
        checks=list(checks or []),
        indexes=list(indexes or []),
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=original_file_path,
    )


def manifest(nodes, project_name):
    return mt().Manifest(
        metadata=mt().new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(n, "unique_id"): n for n in nodes},
    )


def pk():
    return mt().KeyConstraint(name="pk_p", columns=["id"], enforcement="native")


def catalog():
    m = mt()
    unmodelled = [
        {"kind": "column", "name": "ip", "reason": "r"},
        {"kind": "unique", "name": "uq_ip", "reason": "r"},
        {"kind": "foreign_key", "name": "fk_far", "reason": "r"},
        {"kind": "check", "name": "ck_ip", "reason": "r"},
        {"kind": "index", "name": "ix_expr", "reason": "r"},
    ]
    n = node(
        "table.core.product",
        "table",
        None,
        [col("id", "integer"), col("ip", "INET", {"physical_type": "INET"}), col("old", "integer")],
        primary_key=pk(),
        unique_keys=[m.KeyConstraint(name="uq_ip", columns=["ip"], enforcement="native")],
        foreign_keys=[m.ForeignKey(
            name="fk_far", columns=["old"], ref_unique_id="table.auth.users",
            referenced_columns=["id"], on_delete="no_action", on_update="no_action",
            cardinality="many_to_one", optional=False, enforcement="native",
        )],
        checks=[
            m.Check(name="ck_ip", expression="ip > 1", enforcement="native"),
            m.Check(name="ck_old", expression="old > 1", enforcement="native"),
        ],
        indexes=[m.Index(name="ix_old", columns=["old"], unique=False)],
        meta={"unmodelled": unmodelled},
    )
    return manifest([n], None)


def desired(extra_columns=None, indexes=None):
    n = node(
        "entity.shop.product",
        "entity",
        "shop",
        [col("id", "integer")] + list(extra_columns or []),
        primary_key=pk(),
        indexes=indexes,
        original_file_path="models/product.yml",
    )
    return manifest([n], "shop")


MODES = {"entity.shop.product": {"pk_p": "native"}}

BASE_UNMANAGED = [
    "check ck_ip on core.product",
    "column ip on core.product",
    "foreign_key fk_far on core.product",
    "index ix_expr on core.product",
    "unique uq_ip on core.product",
]


def summary(cs):
    out = []
    for c in field(cs, "changes"):
        out.append((field(c, "kind"), field(c, "column"), field(c, "constraint")))
    return out


def _lower(x):
    return x.lower() if isinstance(x, str) else x


def test_unmodelled_entries_left_alone_without_previous():
    cs = diff_engine.diff(desired(), catalog(), dc().BaseDialect(), MODES, previous=None)
    assert summary(cs) == [
        ("drop_column", "old", None),
        ("drop_constraint", None, "ck_old"),
        ("drop_index", None, "ix_old"),
    ]
    assert list(field(cs, "unmanaged")) == BASE_UNMANAGED
    assert list(field(cs, "warnings")) == []


def test_previous_deployed_column_and_index_are_dropped():
    prev_node = node(
        "entity.shop.product",
        "entity",
        "shop",
        [col("id", "integer"), col("IP", "integer")],
        primary_key=pk(),
        indexes=[mt().Index(name="ix_expr", columns=["id"], unique=False)],
        original_file_path="models/product.yml",
    )
    previous = manifest([prev_node], "shop")
    cs = diff_engine.diff(desired(), catalog(), dc().BaseDialect(), MODES, previous=previous)
    got = {(k, _lower(c), _lower(n)) for k, c, n in summary(cs)}
    for expected in [
        ("drop_column", "old", None),
        ("drop_constraint", None, "ck_old"),
        ("drop_index", None, "ix_old"),
        ("drop_column", "ip", None),
        ("drop_index", None, "ix_expr"),
    ]:
        assert expected in got, (expected, got)
    unmanaged = [u.lower() for u in field(cs, "unmanaged")]
    assert "column ip on core.product" not in unmanaged
    assert "index ix_expr on core.product" not in unmanaged


def test_desired_index_matching_listed_index_warns():
    d = desired(indexes=[mt().Index(name="IX_EXPR", columns=["id"], unique=False)])
    cs = diff_engine.diff(d, catalog(), dc().BaseDialect(), MODES, previous=None)
    for k, c, n in summary(cs):
        assert _lower(n) != "ix_expr", (k, c, n)
    unmanaged = [u.lower() for u in field(cs, "unmanaged")]
    assert "index ix_expr on core.product" not in unmanaged
    assert list(field(cs, "warnings")) == [
        "index IX_EXPR on core.product exists, but r; the plan leaves it as it is"
    ]


def test_desired_column_matching_listed_column_is_compared():
    d = desired(extra_columns=[col("ip", "integer")])
    cs = diff_engine.diff(d, catalog(), dc().BaseDialect(), MODES, previous=None)
    alters = [c for c in field(cs, "changes")
              if field(c, "kind") == "alter_column_type" and _lower(field(c, "column")) == "ip"]
    assert len(alters) == 1
    ch = alters[0]
    assert field(ch, "classification") == "destructive"
    assert field(field(ch, "detail"), "change") == "incompatible"
    unmanaged = [u.lower() for u in field(cs, "unmanaged")]
    assert "column ip on core.product" not in unmanaged