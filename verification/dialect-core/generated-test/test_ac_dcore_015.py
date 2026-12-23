# hotdocs-criterion: sha256:9e636daa38a7224ccafe99ae53eadcfd2638c5d1f375a35450e08da49a8fdb94
import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _find_dependency_file(slug):
    module_name = slug.replace("-", "_")
    here = Path(dialect_core.__file__).resolve()
    candidates = []
    for parent in here.parents:
        if parent.name == "gen":
            candidates.append(parent / slug)
            candidates.append(parent.parent / "gen" / slug)
    cwd_gen = Path(os.getcwd()) / "gen" / slug
    candidates.append(cwd_gen)
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise RuntimeError("cannot locate dependency " + slug)


def _manifest_types():
    module_name = "manifest_types"
    path = _find_dependency_file("manifest-types").resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def _build_node():
    mt = _manifest_types()
    column = mt.Column(
        name="amount",
        type="bigint",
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
    check = mt.Check(name="ck_t_amount", expression="amount >= 0", enforcement="auto")
    pk = mt.KeyConstraint(name="pk_t", columns=["amount"], enforcement="auto")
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
        primary_key=pk,
        unique_keys=[],
        foreign_keys=[],
        checks=[check],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )
    return node, check, pk


def test_ac_dcore_015_add_constraint_warning_returns_none():
    dialect = dialect_core.BaseDialect()
    node, check, pk = _build_node()

    check_warning = dialect.add_constraint_warning(node, "check", check, "native")
    pk_warning = dialect.add_constraint_warning(node, "primary_key", pk, "informational")

    assert check_warning is None
    assert pk_warning is None