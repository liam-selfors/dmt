# hotdocs-criterion: sha256:5b96541a509e5f03680989f573a731a5bc524831028b534b993a530ad0ccff77
"""AC-REV-009: produced model files are template-escaped (R-REV-008)."""

import importlib.util
import sys
from pathlib import Path

import pytest

import reverse_engineer

yaml = pytest.importorskip("yaml")
jinja2_sandbox = pytest.importorskip("jinja2.sandbox")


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


def _single_text(files):
    assert isinstance(files, dict)
    assert len(files) == 1, sorted(files)
    key = next(iter(files))
    assert key.replace("\\", "/") == "main/t.yml", key
    text = files[key]
    assert isinstance(text, str)
    return text


def _render(text):
    env = jinja2_sandbox.ImmutableSandboxedEnvironment(keep_trailing_newline=True)
    return env.from_string(text).render()


def _walk(value):
    yield value
    if isinstance(value, dict):
        for v in value.values():
            yield from _walk(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk(v)


def _find_table(data):
    for v in _walk(data):
        if isinstance(v, dict) and v.get("name") == "t" and isinstance(v.get("columns"), list):
            return v
    raise AssertionError("no table mapping named t in parsed model file: %r" % (data,))


def _find_column(table, name):
    for c in table["columns"]:
        if isinstance(c, dict) and c.get("name") == name:
            return c
    raise AssertionError("no column " + repr(name))


def _all_check_expressions(data):
    out = []
    for v in _walk(data):
        if isinstance(v, dict) and "expression" in v:
            out.append(v["expression"])
    return out


def test_ac_rev_009_template_text_is_escaped_and_round_trips():
    catalog = _catalog(
        "Total {{ 7 * 7 }}",
        "a {% b %} c {# d #}",
        "'{{x}}'",
        "note <> '{%'",
    )
    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=True)
    text = _single_text(files)

    assert "Total {{ '{{' }} 7 * 7 }}" in text, text
    assert "a {{ '{%' }} b %} c {{ '{#' }} d #}" in text, text
    assert "'{{ '{{' }}x}}'" in text, text
    assert "note <> '{{ '{%' }}'" in text, text
    assert "{{ 7" not in text, text

    rendered = _render(text)
    data = yaml.safe_load(rendered)
    table = _find_table(data)
    assert table.get("description") == "Total {{ 7 * 7 }}"
    id_col = _find_column(table, "id")
    assert id_col.get("description") == "a {% b %} c {# d #}"
    note_col = _find_column(table, "note")
    assert note_col.get("default") == "'{{x}}'"
    assert "note <> '{%'" in _all_check_expressions(data)


def test_ac_rev_009_text_without_template_markers_is_unchanged():
    catalog = _catalog(
        "Total of orders",
        "a b c d",
        "'x'",
        "note <> 'y'",
    )
    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=True)
    text = _single_text(files)

    # No escape is introduced: the text is exactly what serialization alone gives.
    assert "{{" not in text, text
    assert "{%" not in text, text
    assert "{#" not in text, text

    # Rendering is then the identity, so the text is the same as without escaping.
    assert _render(text) == text

    data = yaml.safe_load(text)
    table = _find_table(data)
    assert table.get("description") == "Total of orders"
    assert _find_column(table, "id").get("description") == "a b c d"
    assert _find_column(table, "note").get("default") == "'x'"
    assert "note <> 'y'" in _all_check_expressions(data)

    # Deterministic: producing again gives the same text.
    again = _single_text(
        reverse_engineer.to_model_files(catalog, keep_constraint_names=True)
    )
    assert again == text