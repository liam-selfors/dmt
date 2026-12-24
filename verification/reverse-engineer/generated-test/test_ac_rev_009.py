# hotdocs-criterion: sha256:75927b222ff1247a04f905a05f53dd999af8ab3872dbb63aaa8a9a9054eb5317
import importlib.util
import sys
from pathlib import Path

import jinja2.sandbox
import yaml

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
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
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
    keys = [k for k in files if str(k).replace("\\", "/").endswith("t.yml")]
    assert len(keys) == 1, files.keys()
    return files[keys[0]]


def _render(text):
    env = jinja2.sandbox.ImmutableSandboxedEnvironment()
    return env.from_string(text).render()


def _entity(parsed):
    entities = parsed["entities"]
    assert len(entities) == 1
    return entities[0]


def _col(entity, name):
    for c in entity["columns"]:
        if c["name"] == name:
            return c
    raise AssertionError("column not found: " + name)


def test_ac_rev_009_template_escaping():
    catalog = _catalog(
        "Total {{ 7 * 7 }}",
        "a {% b %} c {# d #}",
        "'{{x}}'",
        "note <> '{%'",
    )
    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=True)
    text = _only_text(files)

    assert "Total {{ '{{' }} 7 * 7 }}" in text
    assert "a {{ '{%' }} b %} c {{ '{#' }} d #}" in text
    assert "'{{ '{{' }}x}}'" in text
    assert "note <> '{{ '{%' }}'" in text
    assert "{{ 7" not in text

    parsed = yaml.safe_load(_render(text))
    entity = _entity(parsed)
    assert entity["description"] == "Total {{ 7 * 7 }}"
    assert _col(entity, "id")["description"] == "a {% b %} c {# d #}"
    assert _col(entity, "note")["default"] == "'{{x}}'"
    checks = entity["checks"]
    assert len(checks) == 1
    assert checks[0]["expression"] == "note <> '{%'"
    assert checks[0]["name"] == "ck_note"


def test_ac_rev_009_plain_catalog_unchanged():
    catalog = _catalog("Total 49", "a b c d", "'x'", "note <> 'y'")
    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=True)
    text = _only_text(files)

    # No escape is introduced when no value holds a template opener.
    assert "{{" not in text
    assert "{%" not in text
    assert "{#" not in text

    rendered = _render(text)
    assert rendered.rstrip("\n") == text.rstrip("\n")

    parsed = yaml.safe_load(rendered)
    entity = _entity(parsed)
    assert entity["description"] == "Total 49"
    assert _col(entity, "id")["description"] == "a b c d"
    assert _col(entity, "note")["default"] == "'x'"
    assert entity["checks"][0]["expression"] == "note <> 'y'"