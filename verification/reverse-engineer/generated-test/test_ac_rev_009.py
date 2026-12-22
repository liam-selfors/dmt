# hotdocs-criterion: sha256:f640c17ec6d4b48bbccb5b494c4bb0c138176c1048e844a21a77fd07afa53501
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
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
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


def _catalog(table_desc, id_desc, note_default, check_expr):
    mt = _manifest_types()
    node = {
        "unique_id": "table.main.t",
        "resource_type": "table",
        "package": "",
        "name": "t",
        "database": None,
        "schema": "main",
        "source_name": None,
        "description": table_desc,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("id", "bigint", nullable=False, description=id_desc),
            _column("note", "string", default=note_default),
        ],
        "primary_key": {"name": "pk_t", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [{"name": "ck_note", "expression": check_expr, "enforcement": "auto"}],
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
    assert len(files) == 1, files.keys()
    return next(iter(files.values()))


def _walk(value):
    yield value
    if isinstance(value, dict):
        for v in value.values():
            yield from _walk(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk(v)


def _table(doc):
    for v in _walk(doc):
        if isinstance(v, dict) and v.get("name") == "t" and "columns" in v:
            return v
    raise AssertionError("table t not found in " + repr(doc))


def _render(text):
    env = jinja2.sandbox.ImmutableSandboxedEnvironment()
    return env.from_string(text).render()


def _check_values(doc, table_desc, id_desc, note_default, check_expr):
    table = _table(doc)
    assert table.get("description") == table_desc
    cols = {c["name"]: c for c in table["columns"]}
    assert cols["id"].get("description") == id_desc
    assert cols["note"].get("default") == note_default
    exprs = [
        v["expression"]
        for v in _walk(doc)
        if isinstance(v, dict) and "expression" in v
    ]
    exprs += [
        v for v in _walk(table.get("checks", [])) if isinstance(v, str)
    ]
    assert check_expr in exprs, exprs


TABLE_DESC = "Total {{ 7 * 7 }}"
ID_DESC = "a {% b %} c {# d #}"
NOTE_DEFAULT = "'{{x}}'"
CHECK_EXPR = "note <> '{%'"


def test_ac_rev_009_escaped_text_contains_escapes():
    catalog = _catalog(TABLE_DESC, ID_DESC, NOTE_DEFAULT, CHECK_EXPR)
    text = _file_text(reverse_engineer.to_model_files(catalog, keep_constraint_names=True))
    assert "Total {{ '{{' }} 7 * 7 }}" in text
    assert "a {{ '{%' }} b %} c {{ '{#' }} d #}" in text
    assert "'{{ '{{' }}x}}'" in text
    assert "note <> '{{ '{%' }}'" in text
    assert "{{ 7" not in text


def test_ac_rev_009_render_and_parse_round_trip():
    catalog = _catalog(TABLE_DESC, ID_DESC, NOTE_DEFAULT, CHECK_EXPR)
    text = _file_text(reverse_engineer.to_model_files(catalog, keep_constraint_names=True))
    doc = yaml.safe_load(_render(text))
    _check_values(doc, TABLE_DESC, ID_DESC, NOTE_DEFAULT, CHECK_EXPR)


def test_ac_rev_009_plain_catalog_unchanged():
    table_desc = "Total orders"
    id_desc = "a b c"
    note_default = "'x'"
    check_expr = "note <> ''"
    catalog = _catalog(table_desc, id_desc, note_default, check_expr)
    text = _file_text(reverse_engineer.to_model_files(catalog, keep_constraint_names=True))
    # No escaping was applied: no template markers appear at all.
    assert "{{" not in text
    assert "{%" not in text
    assert "{#" not in text
    # Rendering leaves the text as written (Jinja drops at most one trailing newline).
    rendered = _render(text)
    assert rendered == text or rendered + "\n" == text
    _check_values(yaml.safe_load(text), table_desc, id_desc, note_default, check_expr)