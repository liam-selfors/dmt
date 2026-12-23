# hotdocs-criterion: sha256:a805f06d225641ae79ee67a0c7a9df618b336e345216971eb80543c9405520dd
import importlib.util
import sys
from pathlib import Path

import pytest

import reverse_engineer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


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
    assert len(files) == 1, sorted(files)
    return next(iter(files.values()))


def _render(text):
    sandbox = pytest.importorskip("jinja2.sandbox")
    env = sandbox.ImmutableSandboxedEnvironment(keep_trailing_newline=True)
    return env.from_string(text).render()


def _entity(data):
    assert isinstance(data, dict)
    entities = data.get("entities") or []
    for e in entities:
        if e.get("name") == "t":
            return e
    raise AssertionError("entity t not found in " + repr(data))


def _column(entity, name):
    for c in entity.get("columns") or []:
        if c.get("name") == name:
            return c
    raise AssertionError("column " + repr(name) + " not found")


def _check(entity, name):
    for c in entity.get("checks") or []:
        if c.get("name") == name:
            return c
    raise AssertionError("check " + repr(name) + " not found")


def test_ac_rev_009_template_text_is_escaped_and_round_trips():
    yaml = pytest.importorskip("yaml")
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

    rendered = _render(text)
    data = yaml.safe_load(rendered)
    entity = _entity(data)
    assert entity.get("description") == "Total {{ 7 * 7 }}"
    assert _column(entity, "id").get("description") == "a {% b %} c {# d #}"
    assert _column(entity, "note").get("default") == "'{{x}}'"
    assert _check(entity, "ck_note").get("expression") == "note <> '{%'"


def test_ac_rev_009_text_without_template_markers_is_unchanged():
    yaml = pytest.importorskip("yaml")
    catalog = _catalog(
        "Total of 7 * 7 } { %",
        "a b c # d",
        "'x'",
        "note <> 'y'",
    )
    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=True)
    text = _only_text(files)

    # No escape was introduced: the text has no template markers at all,
    # so it reads the same before and after Jinja rendering.
    for marker in ("{{", "{%", "{#"):
        assert marker not in text, text
    assert _render(text) == text

    data = yaml.safe_load(text)
    entity = _entity(data)
    assert entity.get("description") == "Total of 7 * 7 } { %"
    assert _column(entity, "id").get("description") == "a b c # d"
    assert _column(entity, "note").get("default") == "'x'"
    assert _check(entity, "ck_note").get("expression") == "note <> 'y'"