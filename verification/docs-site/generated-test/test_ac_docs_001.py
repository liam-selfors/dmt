# hotdocs-criterion: sha256:d8cf7808f33da3a69f706fc9c742ba2b685a3c6983ae0e8cddc9b0eca345ed8c
import importlib.util
import json
import sys
from html.parser import HTMLParser
from pathlib import Path

import docs_site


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
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_, nullable=False):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _entity(name, columns, pk_col, fks):
    uid = "entity.shop." + name
    return uid, {
        "unique_id": uid, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": "sales", "tags": [], "owner": None,
        "meta": {}, "columns": columns,
        "primary_key": {"name": "pk_" + name, "columns": [pk_col], "enforcement": "auto"},
        "unique_keys": [], "foreign_keys": fks, "checks": [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _fk(name, col, ref, ref_col):
    return {
        "name": name, "columns": [col], "ref_unique_id": ref,
        "referenced_columns": [ref_col], "on_delete": "no_action",
        "on_update": "no_action", "cardinality": "many_to_one",
        "optional": False, "enforcement": "auto",
    }


def _manifest():
    nodes = dict([
        _entity("customer", [_column("id", "bigint"), _column("email", "string", True)], "id", []),
        _entity("orders", [_column("id", "bigint"), _column("customer_id", "bigint")], "id",
                [_fk("fk_orders_customer", "customer_id", "entity.shop.customer", "id")]),
        _entity("order_items", [_column("id", "bigint"), _column("order_id", "bigint")], "id",
                [_fk("fk_order_items_orders", "order_id", "entity.shop.orders", "id")]),
    ])
    d = {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "inv-1"},
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return _manifest_types().manifest_from_dict(d)


class _Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.titles = []
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k == "id" and v is not None:
                self.ids.add(v)
        if tag == "title":
            self._in_title = True
            self.titles.append("")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.titles[-1] += data


def test_ac_docs_001(tmp_path):
    out_dir = tmp_path / "docs"
    result = docs_site.generate(_manifest(), str(out_dir))

    assert [str(Path(p)) for p in result] == [
        str(out_dir / "graph.json"),
        str(out_dir / "index.html"),
    ]

    data = json.loads((out_dir / "graph.json").read_text(encoding="utf-8"))
    graph = data["graph"]
    assert len(graph["nodes"]) == 3
    assert len(graph["edges"]) == 2
    node_ids = {n["id"] for n in graph["nodes"]}
    assert set(data["layouts"].keys()) == {"keys", "all", "none"}
    for mode in ("keys", "all", "none"):
        positions = data["layouts"][mode]["positions"]
        for nid in node_ids:
            assert nid in positions, (mode, nid)
    assert "plan" in data
    assert data["plan"] is None

    html_text = (out_dir / "index.html").read_text(encoding="utf-8")
    assert "<title>shop data model</title>" in html_text
    parser = _Collector()
    parser.feed(html_text)
    parser.close()
    assert parser.titles == ["shop data model"]
    assert "dmt-erd" in parser.ids
    assert "dmt-search" in parser.ids
    assert "tab-dictionary" in parser.ids
    assert "tab-changes" not in parser.ids