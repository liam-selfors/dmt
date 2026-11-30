# hotdocs-criterion: sha256:88d815f953dc4eb09056273b8ba67e2e65511f36ca3b9bd78ae16ccdb2501f5f
"""AC-DOCS-002: embedded data never closes a script early; titles are HTML-escaped."""

import importlib.util
import json
import re
import sys
from pathlib import Path

import docs_site


EVIL = "</script><script>alert(1)</script>"
TITLE = "A & B"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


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


def _manifest():
    mt = _manifest_types()
    node = {
        "unique_id": "entity.shop.orders",
        "resource_type": "entity",
        "package": "shop",
        "name": "orders",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": EVIL,
        "subject_area": None,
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
    d = {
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
    return mt.manifest_from_dict(d)


def _generate(tmp_path):
    out = tmp_path / "site"
    out.mkdir()
    docs_site.generate(_manifest(), str(out), title=TITLE)
    index = out / "index.html"
    assert index.is_file()
    return index, index.read_text(encoding="utf-8")


def _data_text(html):
    m = re.search(r'<script[^>]*id="dmt-data"[^>]*>(.*?)</script>', html, re.DOTALL)
    assert m is not None, "no #dmt-data script element"
    return m.group(1)


def test_script_close_count_matches_script_elements(tmp_path):
    _, html = _generate(tmp_path)
    # One JSON data script plus three module scripts.
    opening = len(re.findall(r"<script\b", html))
    assert opening == 4
    assert html.count("</script") == opening


def test_embedded_data_escapes_less_than(tmp_path):
    _, html = _generate(tmp_path)
    data_text = _data_text(html)
    assert "<" not in data_text
    assert "\\u003c/script>\\u003cscript>alert(1)\\u003c/script>" in data_text
    assert "\\u003c/script>" in data_text
    data = json.loads(data_text)
    nodes = {n["id"]: n for n in data["graph"]["nodes"]}
    assert nodes["entity.shop.orders"]["description"] == EVIL


def test_title_is_html_escaped(tmp_path):
    _, html = _generate(tmp_path)
    assert "<title>A &amp; B</title>" in html
    assert "<title>A & B</title>" not in html


def test_page_runs_no_injected_script(tmp_path, browser):
    index, _ = _generate(tmp_path)
    page = browser.open(index)
    assert page.title() == TITLE
    assert page.dialogs() == []