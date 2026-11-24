# hotdocs-criterion: sha256:5a52b7a1838e8f60cff2f0640789842d8ffb358ed73f2986e591df653f094aa0
import importlib.util
import json
import sys
from pathlib import Path

import docs_site


DESCRIPTION = "</script><script>alert(1)</script>"
TITLE = "A & B"
DATA_OPEN = '<script type="application/json" id="dmt-data">'


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(docs_site.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_, nullable, description=""):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _manifest_dict():
    node = {
        "unique_id": "entity.shop.orders",
        "resource_type": "entity",
        "package": "shop",
        "name": "orders",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": DESCRIPTION,
        "subject_area": "sales",
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column("id", "bigint", False)],
        "primary_key": {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/orders.yml",
    }
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.orders": node},
    }


def _generate(tmp_path):
    mt = _manifest_types()
    manifest = mt.manifest_from_dict(_manifest_dict())
    out_dir = tmp_path / "site"
    out_dir.mkdir()
    docs_site.generate(manifest, str(out_dir), title=TITLE)
    return (out_dir / "index.html").read_text(encoding="utf-8")


def _data_section(html):
    start = html.index(DATA_OPEN) + len(DATA_OPEN)
    end = html.index("</script", start)
    return start, end


def test_ac_docs_002_script_close_count_matches_script_elements(tmp_path):
    html = _generate(tmp_path)
    opens = html.count("<script")
    closes = html.count("</script")
    # one data script plus three module scripts
    assert opens == 4
    assert closes == opens


def test_ac_docs_002_embedded_data_escapes_less_than(tmp_path):
    html = _generate(tmp_path)
    start, end = _data_section(html)
    data_text = html[start:end]
    assert "<" not in data_text
    assert "\\u003c/script>" in data_text
    assert "\\u003c/script>\\u003cscript>alert(1)\\u003c/script>" in data_text
    data = json.loads(data_text)
    nodes = field(field(data, "graph"), "nodes")
    descriptions = [field(n, "description") for n in nodes]
    assert DESCRIPTION in descriptions


def test_ac_docs_002_title_is_html_escaped(tmp_path):
    html = _generate(tmp_path)
    assert "<title>A &amp; B</title>" in html
    start, end = _data_section(html)
    outside = html[:start] + html[end:]
    assert "A & B" not in outside
    assert DESCRIPTION not in outside