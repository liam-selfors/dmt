# hotdocs-criterion: sha256:f677451ccec4ecfe267e0c3426222eaadf64a906dea08007ee15353c3b547a1d
import importlib.util
import sys
from pathlib import Path

import docs_site


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(docs_site.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _manifest():
    manifest_types = _load_dep("manifest-types")
    node = {
        "unique_id": "entity.shop.orders",
        "resource_type": "entity",
        "package": "shop",
        "name": "orders",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": "sales",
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
    return manifest_types.manifest_from_dict(d)


def test_ac_docs_006_module_scripts_in_order_and_export_button(tmp_path):
    manifest = _manifest()
    out_dir = tmp_path / "docs"

    docs_site.generate(manifest, str(out_dir))

    index = out_dir / "index.html"
    assert index.is_file()
    html = index.read_text(encoding="utf-8")

    render = _load_dep("erd-viewer-render")
    interact = _load_dep("erd-viewer-interact")
    page_js = (_gen_dir() / "docs-site" / "static" / "page.js").read_text(encoding="utf-8")

    blocks = [
        '<script type="module">\n' + render.asset_text() + "\ninit(document);\n</script>",
        '<script type="module">\n' + interact.asset_text() + "\ninit(document);\n</script>",
        '<script type="module">\n' + page_js + "\ninit(document);\n</script>",
    ]

    pos = 0
    for i, block in enumerate(blocks):
        found = html.find(block, pos)
        assert found != -1, "module script block " + str(i) + " missing or out of order"
        pos = found + len(block)

    assert '<button id="dmt-export">Export SVG</button>' in html
    assert "DMT.createViewer" not in html