# hotdocs-criterion: sha256:3d883706e3cffc038a6d311ab6e8c83fd70c6edb0d5e79177e68227c16c7e5c3
"""AC-REV-009: produced model files are written with template escaping (R-REV-008)."""

import importlib.util
import sys
from pathlib import Path

import pytest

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


def _catalog(mt, table_description, id_description, note_default, check_expression):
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
            {
                "name": "id",
                "type": "bigint",
                "nullable": False,
                "default": None,
                "identity": False,
                "description": id_description,
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            },
            {
                "name": "note",
                "type": "string",
                "nullable": True,
                "default": note_default,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            },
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
    assert len(files) == 1
    path = next(iter(files))
    assert path.replace("\\", "/") == "main/t.yml"
    return files[path]


def _render(text):
    jinja2_sandbox = pytest.importorskip("jinja2.sandbox")
    env = jinja2_sandbox.ImmutableSandboxedEnvironment()
    return env.from_string(text).render()


def _entity(parsed):
    entities = parsed["entities"]
    assert len(entities) == 1
    return entities[0]


def _column(entity, name):
    matches = [c for c in entity["columns"] if c["name"] == name]
    assert len(matches) == 1
    return matches[0]


def _check(entity, name):
    matches = [c for c in entity.get("checks") or [] if c["name"] == name]
    assert len(matches) == 1
    return matches[0]


def test_ac_rev_009_template_escaping():
    yaml = pytest.importorskip("yaml")
    mt = _manifest_types()

    table_description = "Total {{ 7 * 7 }}"
    id_description = "a {% b %} c {# d #}"
    note_default = "'{{x}}'"
    check_expression = "note <> '{%'"

    catalog = _catalog(mt, table_description, id_description, note_default, check_expression)
    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=True)
    text = _only_text(files)

    assert "Total {{ '{{' }} 7 * 7 }}" in text
    assert "a {{ '{%' }} b %} c {{ '{#' }} d #}" in text
    assert "'{{ '{{' }}x}}'" in text
    assert "note <> '{{ '{%' }}'" in text
    assert "{{ 7" not in text

    rendered = _render(text)
    parsed = yaml.safe_load(rendered)
    entity = _entity(parsed)
    assert entity["description"] == table_description
    assert _column(entity, "id")["description"] == id_description
    assert _column(entity, "note")["default"] == note_default
    assert _check(entity, "ck_note")["expression"] == check_expression


def test_ac_rev_009_clean_catalog_text_unchanged():
    yaml = pytest.importorskip("yaml")
    mt = _manifest_types()

    table_description = "Total 49"
    id_description = "a b c d"
    note_default = "'x'"
    check_expression = "note <> 'y'"

    catalog = _catalog(mt, table_description, id_description, note_default, check_expression)
    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=True)
    text = _only_text(files)

    # No escape is inserted when no value holds "{{", "{%" or "{#".
    assert "{{" not in text
    assert "{%" not in text
    assert "{#" not in text

    # The plain YAML text is what the file holds: rendering changes nothing
    # (apart from Jinja dropping one trailing newline) and parses to the values.
    rendered = _render(text)
    assert rendered == text or rendered + "\n" == text

    parsed_direct = yaml.safe_load(text)
    parsed_rendered = yaml.safe_load(rendered)
    assert parsed_direct == parsed_rendered

    entity = _entity(parsed_direct)
    assert entity["description"] == table_description
    assert _column(entity, "id")["description"] == id_description
    assert _column(entity, "note")["default"] == note_default
    assert _check(entity, "ck_note")["expression"] == check_expression