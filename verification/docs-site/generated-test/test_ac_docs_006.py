# hotdocs-criterion: sha256:d710da65fc34283cf353a86b8c15b9dddb5635f56754bdc1c461699ac51bd4ce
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
    return load_module(str(path), module_name)


def _manifest():
    mt = _load_dep("manifest-types")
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
    return mt.manifest_from_dict(d)


def test_ac_docs_006_inline_module_scripts_in_order(tmp_path):
    manifest = _manifest()
    out_dir = tmp_path / "docs"
    docs_site.generate(manifest, str(out_dir))

    html = (out_dir / "index.html").read_text(encoding="utf-8")

    render = _load_dep("erd-viewer-render")
    interact = _load_dep("erd-viewer-interact")
    page_js = (_gen_dir() / "docs-site" / "static" / "page.js").read_text(encoding="utf-8")

    blocks = [
        "<script type=\"module\">\n" + render.asset_text() + "\ninit(document);\n</script>",
        "<script type=\"module\">\n" + interact.asset_text() + "\ninit(document);\n</script>",
        "<script type=\"module\">\n" + page_js + "\ninit(document);\n</script>",
    ]

    pos = 0
    for i, block in enumerate(blocks):
        idx = html.find(block, pos)
        assert idx >= 0, "module script block " + str(i) + " missing or out of order"
        pos = idx + len(block)

    assert '<button id="dmt-export">Export SVG</button>' in html
    assert "DMT.createViewer" not in html