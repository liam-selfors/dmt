# hotdocs-criterion: sha256:7a436ca156f3499ae294f38d13f8fa29470999c53397b0bdcbca621fc4b870e4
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
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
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
        },
    }
    return manifest_types.manifest_from_dict(d)


def _block(text):
    return '<script type="module">\n' + text + "\ninit(document);\n</script>"


def test_ac_docs_006_inlines_three_module_scripts_in_order(tmp_path):
    manifest = _manifest()
    out_dir = tmp_path / "docs"
    docs_site.generate(manifest, str(out_dir))

    html = (out_dir / "index.html").read_text(encoding="utf-8")

    render = _load_dep("erd-viewer-render")
    interact = _load_dep("erd-viewer-interact")
    page_js = (_gen_dir() / "docs-site" / "static" / "page.js").read_text(encoding="utf-8")

    render_block = _block(render.asset_text())
    interact_block = _block(interact.asset_text())
    page_block = _block(page_js)

    i_render = html.find(render_block)
    assert i_render >= 0, "erd-viewer-render module script not inlined verbatim"
    i_interact = html.find(interact_block, i_render + len(render_block))
    assert i_interact >= 0, "erd-viewer-interact module script not inlined after viewer"
    i_page = html.find(page_block, i_interact + len(interact_block))
    assert i_page >= 0, "page.js module script not inlined after explorer"

    assert '<button id="dmt-export">Export SVG</button>' in html
    assert "DMT.createViewer" not in html