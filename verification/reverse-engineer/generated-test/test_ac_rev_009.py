# hotdocs-criterion: sha256:cc5ea0f7f1daa2ed5002aed2a7d2f82e71f1280a73079ac7782a39ef9f09deff
"""AC-REV-009: produced model files are written with template escaping (R-REV-008)."""

import importlib.util
import sys
from pathlib import Path

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "manifest_from_dict"):
        return existing
    gen = next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _column(name, type_, nullable=True, default=None, description=""):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": default,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _catalog(table_description, id_description, note_default, check_expression):
    mt = _manifest_types()
    node = {
        "unique_id": "table.main.t",
        "resource_type": "table",
        "package": None,
        "name": "t",
        "database": None,
        "schema": "main",
        "source_name": None,
        "description": table_description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("id", "bigint", nullable=False, description=id_description),
            _column("note", "string", nullable=True, default=note_default),
        ],
        "primary_key": {"name": "pk_t", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [
            {"name": "ck_note", "expression": check_expression, "enforcement": "auto"}
        ],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.main.t": node},
    }
    return mt.manifest_from_dict(d)


def _only_text(files):
    assert isinstance(files, dict)
    assert len(files) == 1, sorted(files)
    path = next(iter(files))
    assert path.replace("\\", "/") == "main/t.yml", path
    text = files[path]
    assert isinstance(text, str)
    return text


def _find(items, name):
    for item in items:
        if item.get("name") == name:
            return item
    raise AssertionError("no item named " + repr(name) + " in " + repr(items))


def test_ac_rev_009_template_escaping():
    import jinja2.sandbox
    import yaml

    catalog = _catalog(
        "Total {{ 7 * 7 }}",
        "a {% b %} c {# d #}",
        "'{{x}}'",
        "note <> '{%'",
    )
    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=True)
    text = _only_text(files)

    assert "Total {{ '{{' }} 7 * 7 }}" in text, text
    assert "a {{ '{%' }} b %} c {{ '{#' }} d #}" in text, text
    assert "'{{ '{{' }}x}}'" in text, text
    assert "note <> '{{ '{%' }}'" in text, text
    assert "{{ 7" not in text, text

    env = jinja2.sandbox.ImmutableSandboxedEnvironment()
    rendered = env.from_string(text).render()
    data = yaml.safe_load(rendered)

    entities = data["entities"]
    assert len(entities) == 1
    entity = entities[0]
    assert entity["description"] == "Total {{ 7 * 7 }}"

    id_col = _find(entity["columns"], "id")
    assert id_col["description"] == "a {% b %} c {# d #}"

    note_col = _find(entity["columns"], "note")
    assert note_col["default"] == "'{{x}}'"

    check = _find(entity["checks"], "ck_note")
    assert check["expression"] == "note <> '{%'"


def test_ac_rev_009_plain_catalog_unchanged():
    import jinja2.sandbox

    catalog = _catalog(
        "Total of things",
        "the key",
        "'x'",
        "note <> 'y'",
    )
    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=True)
    text = _only_text(files)

    # No template markup in the catalog, so no escape is written at all.
    assert "{{" not in text, text
    assert "{%" not in text, text
    assert "{#" not in text, text

    # The text is exactly what the plain YAML serialization renders back to.
    env = jinja2.sandbox.ImmutableSandboxedEnvironment(keep_trailing_newline=True)
    assert env.from_string(text).render() == text

    # Deterministic: producing the files again gives the same text.
    again = _only_text(
        reverse_engineer.to_model_files(catalog, keep_constraint_names=True)
    )
    assert again == text