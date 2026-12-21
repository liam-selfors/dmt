# hotdocs-criterion: sha256:f16aed7b3627c1c36fb1c90e9eea5568494f0e1d5bc7c06ca3d1618d8a8ad31c
import copy
import importlib.util
import sys
from dataclasses import dataclass, field as dc_field
from pathlib import Path
from typing import Any, Optional

import pytest

import model_linter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_manifest_types_paths():
    seen = []
    here = Path(model_linter.__file__).resolve()
    roots = []
    for p in here.parents:
        if p.name == "gen":
            roots.append(p)
        if (p / "gen").is_dir():
            roots.append(p / "gen")
    roots.append(Path.cwd() / "gen")
    for gen in roots:
        base = gen / "manifest-types"
        for cand in (base / "manifest_types.py", base / "manifest_types" / "__init__.py"):
            if cand not in seen:
                seen.append(cand)
    return seen


def _load_manifest_types():
    for path in _candidate_manifest_types_paths():
        if not path.is_file():
            continue
        existing = sys.modules.get("manifest_types")
        if existing is not None:
            f = getattr(existing, "__file__", None)
            if f and Path(f).resolve() == path.resolve():
                return existing
        try:
            return load_module(str(path), "manifest_types")
        except Exception:
            continue
    return None


# Local stand-ins mirroring comp-manifest-types' documented dataclass shapes,
# used only when the real module cannot be located.
@dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Any = None
    identity: bool = False
    description: str = ""
    classification: Optional[str] = None
    tags: list = dc_field(default_factory=list)
    accepted_values: Any = None
    meta: dict = dc_field(default_factory=dict)
    renamed_from: Optional[str] = None


@dataclass
class _KeyConstraint:
    name: Optional[str] = None
    columns: list = dc_field(default_factory=list)
    enforcement: str = "auto"


@dataclass
class _Node:
    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    package: Optional[str] = None
    name: Optional[str] = None
    database: Optional[str] = None
    schema: Optional[str] = None
    source_name: Optional[str] = None
    description: str = ""
    subject_area: Optional[str] = None
    tags: list = dc_field(default_factory=list)
    owner: Optional[str] = None
    meta: dict = dc_field(default_factory=dict)
    columns: list = dc_field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dc_field(default_factory=list)
    foreign_keys: list = dc_field(default_factory=list)
    checks: list = dc_field(default_factory=list)
    indexes: list = dc_field(default_factory=list)
    physical: dict = dc_field(default_factory=dict)
    grants: list = dc_field(default_factory=list)
    renamed_from: Optional[str] = None
    original_file_path: Optional[str] = None


@dataclass
class _Manifest:
    metadata: dict = dc_field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    defaults: dict = dc_field(default_factory=dict)
    nodes: dict = dc_field(default_factory=dict)


COLUMN = {
    "name": "order_id",
    "type": "bigint",
    "nullable": False,
    "default": None,
    "identity": False,
    "description": "",
    "classification": None,
    "tags": [],
    "accepted_values": None,
    "meta": {},
    "renamed_from": None,
}

PK = {"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"}

NODE = {
    "unique_id": "entity.shop.orders",
    "resource_type": "entity",
    "package": "shop",
    "name": "orders",
    "database": None,
    "schema": "core",
    "source_name": None,
    "description": "All orders",
    "subject_area": None,
    "tags": [],
    "owner": None,
    "meta": {},
    "columns": [COLUMN],
    "primary_key": PK,
    "unique_keys": [],
    "foreign_keys": [],
    "checks": [],
    "indexes": [],
    "physical": {},
    "grants": [],
    "renamed_from": None,
    "original_file_path": "models/orders.yml",
}

MANIFEST_DICT = {
    "metadata": {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0a1",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "00000000-0000-0000-0000-000000000000",
    },
    "project_name": "shop",
    "target_name": "dev",
    "adapter_type": "duckdb",
    "defaults": {"enforcement": "auto", "strict_constraints": False},
    "nodes": {"entity.shop.orders": NODE},
}


def _fallback_manifest():
    d = copy.deepcopy(MANIFEST_DICT)
    nd = d["nodes"]["entity.shop.orders"]
    nd["columns"] = [_Column(**c) for c in nd["columns"]]
    nd["primary_key"] = _KeyConstraint(**nd["primary_key"])
    d["nodes"] = {"entity.shop.orders": _Node(**nd)}
    return _Manifest(**d)


@pytest.fixture(scope="module")
def manifest():
    mt = _load_manifest_types()
    if mt is not None:
        try:
            return mt.manifest_from_dict(copy.deepcopy(MANIFEST_DICT))
        except Exception:
            pass
    return _fallback_manifest()


BAD_CONFIGS = [
    {"rules": {"made-up": "warn"}},
    {"rules": {"max-columns": "loud"}},
    {"rules": {"max-columns": {"severity": "warn", "limit": 3}}},
    {"rules": {"naming-convention": {"case": "kebab"}}},
    {"rules": {"max-columns": {"max": 0}}},
    {"other": 1},
]


@pytest.mark.parametrize(
    "config",
    BAD_CONFIGS,
    ids=[
        "unknown-rule",
        "bad-severity",
        "unknown-option",
        "bad-case-value",
        "max-not-positive",
        "unknown-top-level-key",
    ],
)
def test_ac_lint_003_invalid_config_raises(manifest, config):
    with pytest.raises(model_linter.LintConfigError):
        model_linter.lint(manifest, copy.deepcopy(config))


def test_ac_lint_003_lint_config_error_is_value_error():
    assert issubclass(model_linter.LintConfigError, ValueError)