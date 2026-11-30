# hotdocs-criterion: sha256:992741d222b333e99fd1565db525a1460d8db2d63e427017a06b533e7fe99365
"""AC-DOCS-006: index.html inlines the three module scripts in order, has the
export button, and never mentions DMT.createViewer."""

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
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "inv-1",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": {
                "unique_id": "entity.shop.orders",
                "resource_type": "entity",
                "package": "shop",
                "name": "orders",
                "database": None,
                "schema": "core",
                "source_name": None,
                "description": "",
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
                "primary_key": {
                    "name": "pk_orders",
                    "columns": ["id"],
                    "enforcement": "auto",
                },
                "unique_keys": [],
                "foreign_keys": [],
                "checks": [],
                "indexes": [],
                "physical": {},
                "grants": [],
                "renamed_from": None,
                "original_file_path": "models/orders.yml",
            }
        },
    }
    return manifest_types.manifest_from_dict(d)


def _module_script(text):
    return '<script type="module">\n' + text + "\ninit(document);\n</script>"


def test_ac_docs_006_module_scripts_in_order(tmp_path):
    manifest = _manifest()
    out_dir = tmp_path / "docs"
    docs_site.generate(manifest, str(out_dir))

    html = (out_dir / "index.html").read_text(encoding="utf-8")

    render = _load_dep("erd-viewer-render")
    interact = _load_dep("erd-viewer-interact")
    page_js = (_gen_dir() / "docs-site" / "static" / "page.js").read_text(encoding="utf-8")

    s_render = _module_script(render.asset_text())
    s_interact = _module_script(interact.asset_text())
    s_page = _module_script(page_js)

    assert s_render in html
    i_render = html.index(s_render)
    i_interact = html.find(s_interact, i_render + len(s_render))
    assert i_interact != -1, "erd-viewer-interact script missing after erd-viewer-render script"
    i_page = html.find(s_page, i_interact + len(s_interact))
    assert i_page != -1, "page.js script missing after erd-viewer-interact script"

    assert '<button id="dmt-export">Export SVG</button>' in html
    assert "DMT.createViewer" not in html