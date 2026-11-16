import dataclasses
import importlib.util
import os
import sys

import pytest

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Config construction
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class _ProjectConfig:
    name: str
    version: str
    project_dir: str
    profile: str
    model_paths: list
    target_path: str
    packages_install_path: str
    vars: dict
    cli_vars: dict
    defaults: dict
    models: dict
    lint: dict
    quoting: dict
    on_apply_start: list
    on_apply_end: list


@dataclasses.dataclass
class _TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


def _tool_root():
    here = os.path.dirname(os.path.abspath(model_compiler.__file__))
    cur = here
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def _load_project_config_module():
    root = _tool_root()
    if root is None:
        return None
    base = os.path.join(root, "gen", "project-config")
    flat = os.path.join(base, "project_config.py")
    pkg = os.path.join(base, "project_config", "__init__.py")
    path = flat if os.path.isfile(flat) else (pkg if os.path.isfile(pkg) else None)
    if path is None:
        return None
    name = "project_config"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _make_project(project_dir, name):
    try:
        pc = _load_project_config_module()
        if pc is not None:
            return pc.load_project(project_dir)
    except Exception:
        pass
    return _ProjectConfig(
        name=name,
        version="0.1.0",
        project_dir=os.path.abspath(project_dir),
        profile=name,
        model_paths=["models"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": None,
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": None,
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )


def _make_target():
    return _TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


# ---------------------------------------------------------------------------
# Fixture files
# ---------------------------------------------------------------------------

DIMS_MODEL = """version: 1
entities:
  - name: date_dim
    columns:
      - name: date_id
        type: bigint
    primary_key: [date_id]
"""

GOOD_MODEL = """version: 1
sources:
  - name: erp
    schema: erp_raw
    tables:
      - name: regions
        columns:
          - name: region_id
            type: bigint
        primary_key: [region_id]
entities:
  - name: orders
    columns:
      - name: order_id
        type: bigint
      - name: date_id
        type: bigint
      - name: region_id
        type: bigint
    primary_key: [order_id]
    foreign_keys:
      - columns: [date_id]
        references: ref("dims", "date_dim")
      - columns: [region_id]
        references: source("erp", "regions")
"""

BAD_MODEL = """version: 1
entities:
  - name: old_thing
    enabled: false
    columns:
      - name: old_id
        type: bigint
    primary_key: [old_id]
  - name: bad_ghost
    columns:
      - name: bg_id
        type: bigint
      - name: ghost_id
        type: bigint
    primary_key: [bg_id]
    foreign_keys:
      - columns: [ghost_id]
        references: ref("ghost")
  - name: bad_disabled
    columns:
      - name: bd_id
        type: bigint
      - name: old_id
        type: bigint
    primary_key: [bd_id]
    foreign_keys:
      - columns: [old_id]
        references: ref("old_thing")
"""


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build(tmp_path, include_bad):
    proj = tmp_path / "shop"
    _write(str(proj / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    _write(
        str(proj / "dmt_packages" / "dims" / "dmt_project.yml"),
        "name: dims\nconfig-version: 1\n",
    )
    _write(str(proj / "dmt_packages" / "dims" / "models" / "d.yml"), DIMS_MODEL)
    _write(str(proj / "models" / "good.yml"), GOOD_MODEL)
    if include_bad:
        _write(str(proj / "models" / "bad.yml"), BAD_MODEL)
    return _make_project(str(proj), "shop")


def _diags(result):
    return list(field(result, "diagnostics") or [])


def _errors(result):
    return [d for d in _diags(result) if field(d, "severity") == "error"]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_package_ref_and_source_ref_resolve(tmp_path):
    project = _build(tmp_path, include_bad=False)
    result = model_compiler.compile_project(project, _make_target())

    errs = _errors(result)
    assert errs == [], "unexpected errors: %s" % [str(e) for e in errs]
    assert result.ok is True

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.shop.orders" in nodes
    assert "entity.dims.date_dim" in nodes
    assert "source.shop.erp.regions" in nodes

    orders = nodes["entity.shop.orders"]
    fks = list(field(orders, "foreign_keys"))
    by_col = {tuple(field(fk, "columns")): field(fk, "ref_unique_id") for fk in fks}
    assert by_col.get(("date_id",)) == "entity.dims.date_dim"
    assert by_col.get(("region_id",)) == "source.shop.erp.regions"


def test_unresolved_ref_is_e206_and_disabled_ref_is_e207(tmp_path):
    project = _build(tmp_path, include_bad=True)
    result = model_compiler.compile_project(project, _make_target())

    assert result.ok is False
    assert field(result, "manifest") is None

    errs = _errors(result)
    e206 = [d for d in errs if field(d, "code") == "E206"]
    e207 = [d for d in errs if field(d, "code") == "E207"]

    assert any("ghost" in field(d, "message") for d in e206), (
        "expected an E206 mentioning ghost, got: %s" % [str(d) for d in errs]
    )
    assert len(e207) >= 1, "expected an E207, got: %s" % [str(d) for d in errs]

    # The valid references must not have been reported as unresolved.
    for d in e206:
        msg = field(d, "message")
        assert "date_dim" not in msg
        assert "regions" not in msg
    # The disabled-target ref is E207, not merely "ghost"-style E206.
    assert not any("ghost" in field(d, "message") for d in e207)