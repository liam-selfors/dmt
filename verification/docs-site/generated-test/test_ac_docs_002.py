# hotdocs-criterion: sha256:4c76c8b7bff3b00c28bd158978f20a590822f119b11d77f4ad8755b56263301d
import importlib.util
import json
import re
import sys
from pathlib import Path

import docs_site


PAYLOAD = "</script><script>alert(1)</script>"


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
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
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
            "dmt_version": "0.1.0",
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


def test_ac_docs_002_script_breakout_and_title_escaped(tmp_path):
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    docs_site.generate(_manifest(), str(out_dir), title="A & B")

    html = (out_dir / "index.html").read_text(encoding="utf-8")

    script_elements = len(re.findall(r"<script\b", html))
    assert script_elements == 4
    assert html.count("</script") == script_elements

    m = re.search(
        r'<script type="application/json" id="dmt-data">(.*?)</script>',
        html,
        re.DOTALL,
    )
    assert m is not None
    data_text = m.group(1)
    assert "\\u003c/script>" in data_text
    assert "<" not in data_text

    data = json.loads(data_text)
    descriptions = [n["description"] for n in data["graph"]["nodes"]]
    assert PAYLOAD in descriptions

    assert "<title>A &amp; B</title>" in html
    assert "A &amp; B" in html