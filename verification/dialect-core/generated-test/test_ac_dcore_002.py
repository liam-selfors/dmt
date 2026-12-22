# hotdocs-criterion: sha256:94699ecfa1301a66de60a44686cc5d70a8ea2ad6e282b95306c7f9b4d6def100
"""AC-DCORE-002: resolve_enforcement resolves exactly the node's constraints.

Given a node with primary key pk_t, unique key uq_t_a, foreign key fk_t_p,
check ck_t_1 and column status with accepted_values ["a", "b"]
When resolve_enforcement is called with the base Capabilities
Then modes has exactly pk_t, uq_t_a, fk_t_p, ck_t_1 and ck_t_status_values,
and kinds maps them to primary_key, unique, foreign_key, check, check.
"""

import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    dirs = []
    here = Path(dialect_core.__file__).resolve()
    for parent in here.parents:
        if parent.name == "gen":
            dirs.append(parent)
            break
    cwd_gen = Path(os.getcwd()).resolve() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in dirs:
        dirs.insert(0, cwd_gen)
    return dirs


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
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
        existing_file = getattr(existing, "__file__", None) if existing else None
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
        return load_module(str(path), module_name)
    raise RuntimeError("could not locate dependency " + slug)


def _manifest_types():
    return _load_dependency("manifest-types")


def _build_node(mt):
    columns = [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="a", type="string", nullable=True),
        mt.Column(name="p_id", type="bigint", nullable=True),
        mt.Column(
            name="status",
            type="string",
            nullable=True,
            accepted_values=["a", "b"],
        ),
    ]
    return mt.Node(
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
        columns=columns,
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto"),
        unique_keys=[
            mt.KeyConstraint(name="uq_t_a", columns=["a"], enforcement="auto"),
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_t_p",
                columns=["p_id"],
                ref_unique_id="entity.shop.p",
                referenced_columns=["id"],
                on_delete="no_action",
                on_update="no_action",
                cardinality="many_to_one",
                optional=False,
                enforcement="auto",
            ),
        ],
        checks=[
            mt.Check(name="ck_t_1", expression="id > 0", enforcement="auto"),
        ],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )


def test_ac_dcore_002_resolved_constraints_are_exactly_the_nodes():
    mt = _manifest_types()
    node = _build_node(mt)

    caps = dialect_core.BaseDialect().capabilities
    assert field(caps, "dialect") == "ansi"

    resolved = dialect_core.resolve_enforcement(node, caps)

    modes = field(resolved, "modes")
    kinds = field(resolved, "kinds")

    expected_names = {"pk_t", "uq_t_a", "fk_t_p", "ck_t_1", "ck_t_status_values"}
    assert set(modes.keys()) == expected_names
    assert len(modes) == 5

    assert dict(kinds) == {
        "pk_t": "primary_key",
        "uq_t_a": "unique",
        "fk_t_p": "foreign_key",
        "ck_t_1": "check",
        "ck_t_status_values": "check",
    }