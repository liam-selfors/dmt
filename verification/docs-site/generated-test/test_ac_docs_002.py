# hotdocs-criterion: sha256:70cd21a9772d7009ed05138e5a50d0c42606a4ab13090205abfe175a55f0eca2
import importlib.util
import json
import re
import sys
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(docs_site.__file__).resolve().parents if p.name == "gen")


def _load_manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(path, "manifest_types")


def _manifest_dict():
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


def test_ac_docs_002_script_and_html_escaping(tmp_path):
    manifest_types = _load_manifest_types()
    manifest = manifest_types.manifest_from_dict(_manifest_dict())

    out_dir = tmp_path / "docs"
    out_dir.mkdir()
    result = docs_site.generate(manifest, str(out_dir), title=TITLE)
    assert isinstance(result, list)

    index = out_dir / "index.html"
    assert index.is_file()
    html = index.read_text(encoding="utf-8")

    # Exactly as many "</script" occurrences as there are script elements.
    script_open = len(re.findall(r"<script\b", html, flags=re.IGNORECASE))
    script_close = len(re.findall(r"</script", html, flags=re.IGNORECASE))
    assert script_open > 0
    assert script_close == script_open

    # The embedded data block.
    m = re.search(
        r'<script\b[^>]*\bid="dmt-data"[^>]*>(.*?)</script>',
        html,
        flags=re.DOTALL | re.IGNORECASE,
    )
    assert m is not None, "no #dmt-data script element found"
    raw = m.group(1)
    assert 'type="application/json"' in m.group(0)
    # Every "<" in the serialized data was replaced by an escape.
    assert "<" not in raw

    data = json.loads(raw)
    descriptions = [n["description"] for n in data["graph"]["nodes"]]
    assert PAYLOAD in descriptions
    assert "</script>" in data["graph"]["nodes"][descriptions.index(PAYLOAD)]["description"]

    # The title is HTML-escaped.
    assert re.search(r"<title>\s*A &amp; B\s*</title>", html) is not None
    assert "<title>A & B</title>" not in html