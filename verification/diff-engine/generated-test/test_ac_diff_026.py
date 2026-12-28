# hotdocs-criterion: sha256:135d6da966d214f2dc954460a2e5999b9d565d5c8a11f50e14d3f8dc5b29e388
"""AC-DIFF-026: check and index names are matched as the platform stores them
(case-insensitively, cut to max_identifier_length) (R-DIFF-016)."""

import dataclasses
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


def _candidate_gens():
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve())
    seen = []
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            child = p / "gen"
            if child.is_dir() and child not in seen:
                seen.append(child)
    return seen


def _dep_path(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


_STATE = {}


def _gen_dir():
    if "gen" not in _STATE:
        found = None
        for g in _candidate_gens():
            if _dep_path(g, "manifest-types") is not None and _dep_path(g, "dialect-core") is not None:
                found = g
                break
        assert found is not None, "no gen directory with manifest-types and dialect-core found"
        _STATE["gen"] = found
    return _STATE["gen"]


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(_gen_dir(), slug)
    assert path is not None, "dependency not found: " + slug
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    return load_module(str(path), module_name)


def mt():
    return load_dependency("manifest-types")


def dc():
    return load_dependency("dialect-core")


def make_dialect(max_len):
    dialect_core = dc()
    caps = dataclasses.replace(
        dialect_core.BaseDialect.capabilities,
        dialect="duckdb",
        constraint_names=True,
        indexes=True,
        max_identifier_length=max_len,
    )

    class FakeDialect(dialect_core.BaseDialect):
        name = "duckdb"
        variant = None
        capabilities = caps

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.capabilities = caps

    return FakeDialect()


def columns(names):
    manifest_types = mt()
    return [manifest_types.Column(name=n, type="integer") for n in names]


def entity_node(col_names, check_expr, index_cols):
    manifest_types = mt()
    return manifest_types.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        columns=columns(col_names),
        checks=[manifest_types.Check(name="ck_t_amount_positive", expression=check_expr)],
        indexes=[manifest_types.Index(name="ix_t_amount_first", columns=list(index_cols))],
        original_file_path="models/t.yml",
    )


def catalog_node(col_names):
    manifest_types = mt()
    return manifest_types.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        columns=columns(col_names),
        checks=[manifest_types.Check(name="CK_T_AMOUN", expression="(amount > 0)")],
        indexes=[manifest_types.Index(name="ix_t_amoun", columns=["amount"])],
        original_file_path=None,
    )


def manifest_of(node, project_name="shop"):
    manifest_types = mt()
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(node, "unique_id"): node},
    )


MODES = {"entity.shop.t": {"ck_t_amount_positive": "native"}}


def first_case():
    manifest = manifest_of(entity_node(["amount"], "amount > 0", ["amount"]))
    catalog = manifest_of(catalog_node(["amount"]), project_name=None)
    return manifest, catalog, manifest


def second_case():
    manifest = manifest_of(entity_node(["amount", "other"], "amount >= 0", ["amount", "other"]))
    previous = manifest_of(entity_node(["amount", "other"], "amount > 0", ["amount", "other"]))
    catalog = manifest_of(catalog_node(["amount", "other"]), project_name=None)
    return manifest, catalog, previous


def run(case, max_len):
    manifest, catalog, previous = case
    return diff_engine.diff(
        manifest, catalog, make_dialect(max_len), MODES,
        previous=previous, repo_root=str(_gen_dir().parent),
    )


def summary(change_set):
    return sorted(
        (field(c, "kind"), field(c, "constraint"), field(c, "constraint_kind"))
        for c in field(change_set, "changes")
    )


EXPECTED = sorted([
    ("drop_constraint", "CK_T_AMOUN", "check"),
    ("add_constraint", "ck_t_amount_positive", "check"),
    ("drop_index", "ix_t_amoun", "index"),
    ("add_index", "ix_t_amount_first", "index"),
])


def assert_four_changes(change_set):
    assert summary(change_set) == EXPECTED
    for c in field(change_set, "changes"):
        assert field(c, "relation_key") == "core.t"
        assert field(c, "unique_id") == "entity.shop.t"
        kind = field(c, "kind")
        detail = field(c, "detail")
        if kind == "drop_constraint":
            assert field(detail, "name") == "CK_T_AMOUN"
        if kind == "drop_index":
            assert field(detail, "name") == "ix_t_amoun"


def test_cut_names_match_and_give_no_changes():
    result = run(first_case(), 10)
    assert list(field(result, "changes")) == []


def test_changed_objects_use_full_desired_and_catalog_names():
    result = run(second_case(), 10)
    assert_four_changes(result)


def test_full_names_differ_within_63_characters():
    result = run(first_case(), 63)
    assert_four_changes(result)