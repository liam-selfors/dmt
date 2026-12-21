# hotdocs-criterion: sha256:cb08f95197bc0a81b3335b742bcc203896969e01710bc7ccf426c66c8a0e3d96
import importlib.util
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

import docs_site


PAYLOAD = "</script><script>alert(1)</script>"
TITLE = "A & B"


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
    return load_module(path, "manifest_types")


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
        "description": PAYLOAD,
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
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            }
        ],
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
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.orders": node},
    }
    return mt.manifest_from_dict(d)


class _ScriptCounter(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.scripts = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "script":
            self.scripts += 1

    def handle_startendtag(self, tag, attrs):
        if tag.lower() == "script":
            self.scripts += 1


def test_ac_docs_002_embedded_data_and_title_are_escaped(tmp_path, browser):
    out_dir = tmp_path / "site"
    docs_site.generate(_manifest(), str(out_dir), title=TITLE)

    index = out_dir / "index.html"
    assert index.is_file()
    text = index.read_text(encoding="utf-8")

    # Exactly as many "</script" occurrences as script elements.
    counter = _ScriptCounter()
    counter.feed(text)
    counter.close()
    assert counter.scripts == 4
    assert text.lower().count("</script") == counter.scripts

    # The embedded data carries the description, with every "<" escaped.
    m = re.search(
        r'<script type="application/json" id="dmt-data">(.*?)</script>',
        text,
        re.DOTALL,
    )
    assert m is not None
    raw = m.group(1)
    assert "<" not in raw
    assert "\\u003c/script>" in raw
    data = json.loads(raw)
    descriptions = [n["description"] for n in data["graph"]["nodes"]]
    assert descriptions == [PAYLOAD]
    assert "</script>" in descriptions[0]

    # Title is HTML-escaped.
    assert "<title>A &amp; B</title>" in text

    page = browser.open(index)
    assert page.title() == TITLE
    assert page.dialogs() == []