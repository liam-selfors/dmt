# hotdocs-criterion: sha256:869517af5b42e283c289feaf5e49038a2f29cd7af780e6fcc42cdfab5a261b1e
import importlib.util
import re
import sys
from pathlib import Path

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types():
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _catalog():
    mt = _load_manifest_types()
    column = mt.Column(
        name="ID",
        type="integer",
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
        unique_id="table.CORE.ORDERS",
        resource_type="table",
        package=None,
        name="ORDERS",
        database=None,
        schema="CORE",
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
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.CORE.ORDERS": node},
    )


_NAME_RE = re.compile(r"""^\s*(?:-\s+)?name:\s*['"]?([^'"\s#]+)['"]?\s*$""", re.M)
_SCHEMA_RE = re.compile(r"""^\s*(?:-\s+)?schema:\s*['"]?([^'"\s#]+)['"]?\s*$""", re.M)


def _names(text):
    return _NAME_RE.findall(text)


def test_fold_case_lower():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="lower")
    assert list(files.keys()) == ["core/orders.yml"]
    text = files["core/orders.yml"]
    names = _names(text)
    assert "orders" in names
    assert "id" in names
    assert "ORDERS" not in names
    assert "ID" not in names
    for n in names:
        assert n == n.lower(), n
    for s in _SCHEMA_RE.findall(text):
        assert s == "core"
    assert "ORDERS" not in text
    assert "CORE" not in text


def test_fold_case_preserve():
    files = reverse_engineer.to_model_files(_catalog(), fold_case="preserve")
    assert list(files.keys()) == ["CORE/ORDERS.yml"]
    text = files["CORE/ORDERS.yml"]
    names = _names(text)
    assert "ORDERS" in names
    assert "ID" in names
    assert "orders" not in names
    assert "id" not in names
    for s in _SCHEMA_RE.findall(text):
        assert s == "CORE"