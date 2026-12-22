# hotdocs-criterion: sha256:837ef0f42b8943686b77ece4a5c3f82f195209e39eded5e33d310c2d2093f0cc
"""AC-REV-009: catalog text is written with template escaping (R-REV-008)."""

import importlib.util
import sys
from pathlib import Path

import jinja2.sandbox
import yaml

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
    path = path.resolve()
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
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


def _file_text(files):
    assert isinstance(files, dict)
    if "main/t.yml" in files:
        return files["main/t.yml"]
    assert len(files) == 1, sorted(files)
    return next(iter(files.values()))


def _render(text):
    env = jinja2.sandbox.ImmutableSandboxedEnvironment(keep_trailing_newline=True)
    return env.from_string(text).render()


def _find_table(data):
    candidates = []
    for e in data.get("entities") or []:
        candidates.append(e)
    for s in data.get("sources") or []:
        for t in s.get("tables") or []:
            candidates.append(t)
    for c in candidates:
        if isinstance(c, dict) and c.get("name") == "t":
            return c
    raise AssertionError("no table named t in " + repr(data))


def _column(table, name):
    for c in table.get("columns") or []:
        if c.get("name") == name:
            return c
    raise AssertionError("no column " + repr(name) + " in " + repr(table))


def test_ac_rev_009_catalog_text_is_template_escaped():
    catalog = _catalog(
        "Total {{ 7 * 7 }}",
        "a {% b %} c {# d #}",
        "'{{x}}'",
        "note <> '{%'",
    )
    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=True)
    text = _file_text(files)

    assert "Total {{ '{{' }} 7 * 7 }}" in text, text
    assert "a {{ '{%' }} b %} c {{ '{#' }} d #}" in text, text
    assert "'{{ '{{' }}x}}'" in text, text
    assert "note <> '{{ '{%' }}'" in text, text
    assert "{{ 7" not in text, text

    data = yaml.safe_load(_render(text))
    assert isinstance(data, dict)
    table = _find_table(data)
    assert table.get("description") == "Total {{ 7 * 7 }}"
    assert _column(table, "id").get("description") == "a {% b %} c {# d #}"
    assert _column(table, "note").get("default") == "'{{x}}'"
    checks = table.get("checks") or []
    expressions = [c.get("expression") for c in checks if isinstance(c, dict)]
    assert "note <> '{%'" in expressions, checks
    named = [c for c in checks if isinstance(c, dict) and c.get("name") == "ck_note"]
    assert named and named[0].get("expression") == "note <> '{%'"


def test_ac_rev_009_plain_catalog_text_is_unchanged():
    catalog = _catalog(
        "Total 49",
        "a b c d",
        "'x'",
        "note <> 'y'",
    )
    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=True)
    text = _file_text(files)

    # No escaping is introduced when no catalog text holds a template opener.
    assert "{{" not in text, text
    assert "{%" not in text, text
    assert "{#" not in text, text
    assert _render(text) == text

    data = yaml.safe_load(text)
    table = _find_table(data)
    assert table.get("description") == "Total 49"
    assert _column(table, "id").get("description") == "a b c d"
    assert _column(table, "note").get("default") == "'x'"
    expressions = [
        c.get("expression") for c in (table.get("checks") or []) if isinstance(c, dict)
    ]
    assert "note <> 'y'" in expressions