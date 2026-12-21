# hotdocs-criterion: sha256:aaac53726c049e4d320775f276338063deaa18ef4da417e7a51cef00aeb7572e
"""AC-COMP-002: duplicate unique ids (case-insensitive) are E201 at the second declaration."""

import importlib.util
import sys
from pathlib import Path

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _project_config_module():
    gen = next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    if (base / "project_config.py").is_file():
        path = base / "project_config.py"
    else:
        path = base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file:
        try:
            if Path(existing_file).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "project_config")


def _entity_file(name, schema):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: " + name + "\n"
        "    schema: " + schema + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
    )


def _compile(tmp_path, label, first, second):
    """Build a minimal project "shop" with one entity in a.yml and one in b.yml, then compile."""
    project_dir = tmp_path / label / "shop"
    models = project_dir / "models"
    models.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n",
        encoding="utf-8",
    )
    (models / "a.yml").write_text(_entity_file(first[0], first[1]), encoding="utf-8")
    (models / "b.yml").write_text(_entity_file(second[0], second[1]), encoding="utf-8")

    pc = _project_config_module()
    project = pc.load_project(str(project_dir))
    target = pc.load_target(project, profiles_dir=str(project_dir), target="dev")

    # `schema` and `audit_schema` defaults are filled from the target by callers.
    defaults = field(project, "defaults")
    target_schema = field(target, "schema")
    if defaults.get("schema") is None:
        defaults["schema"] = target_schema
    if defaults.get("audit_schema") is None:
        defaults["audit_schema"] = target_schema

    return model_compiler.compile_project(project, target)


def _e201_diagnostics(result):
    return [d for d in field(result, "diagnostics") if field(d, "code") == "E201"]


def _describe(result):
    return [str(d) for d in field(result, "diagnostics")]


def _assert_e201_at_b(result):
    assert not field(result, "ok"), _describe(result)
    assert field(result, "manifest") is None
    e201 = _e201_diagnostics(result)
    assert e201, _describe(result)
    at_b = [d for d in e201 if field(d, "path") == "models/b.yml"]
    assert at_b, _describe(result)
    assert all(field(d, "severity") == "error" for d in at_b)


def test_same_name_different_case_same_schema_is_e201_at_second_file(tmp_path):
    result = _compile(tmp_path, "case1", ("Customer", "core"), ("customer", "core"))
    _assert_e201_at_b(result)


def test_same_name_different_case_different_schema_is_still_e201(tmp_path):
    result = _compile(tmp_path, "case2", ("client", "core"), ("Client", "sales"))
    _assert_e201_at_b(result)


def test_distinct_names_compile_ok_with_both_nodes(tmp_path):
    result = _compile(tmp_path, "case3", ("client", "core"), ("account", "sales"))
    assert field(result, "ok"), _describe(result)
    assert _e201_diagnostics(result) == []
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.shop.client" in nodes
    assert "entity.shop.account" in nodes