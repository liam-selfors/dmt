# hotdocs-criterion: sha256:39b826fe7941234ed1fd8cdad1e75f6e4bdbd712f5d53ce2e5ba0af2938a6981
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


VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "source", "track", "wbr"}


class TreeParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = {"tag": "#root", "attrs": {}, "children": []}
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        el = {"tag": tag, "attrs": dict(attrs), "children": []}
        self.stack[-1]["children"].append(el)
        if tag not in VOID:
            self.stack.append(el)

    def handle_startendtag(self, tag, attrs):
        el = {"tag": tag, "attrs": dict(attrs), "children": []}
        self.stack[-1]["children"].append(el)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i]["tag"] == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1]["children"].append(data)


def parse(text):
    p = TreeParser()
    p.feed(text)
    p.close()
    return p.root


def iter_elements(el):
    for c in el["children"]:
        if isinstance(c, dict):
            yield c
            yield from iter_elements(c)


def find_id(root, ident):
    found = [e for e in iter_elements(root) if e["attrs"].get("id") == ident]
    return found


def text_of(el):
    out = []
    for c in el["children"]:
        if isinstance(c, str):
            out.append(c)
        else:
            out.append(text_of(c))
    return "".join(out)


def column(name, type_, nullable):
    return {"name": name, "type": type_, "nullable": nullable, "default": None,
            "identity": False, "description": "", "classification": None,
            "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None}


def node(name, columns, primary_key, foreign_keys, checks):
    return {"unique_id": "entity.shop." + name, "resource_type": "entity",
            "package": "shop", "name": name, "database": None, "schema": "core",
            "source_name": None, "description": "", "subject_area": None,
            "tags": [], "owner": None, "meta": {}, "columns": columns,
            "primary_key": primary_key, "unique_keys": [],
            "foreign_keys": foreign_keys, "checks": checks, "indexes": [],
            "physical": {}, "grants": [], "renamed_from": None,
            "original_file_path": "models/" + name + ".yml"}


def build_manifest():
    mt = _manifest_types()
    customer = node(
        "customer",
        [column("id", "bigint", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
        [],
    )
    orders = node(
        "orders",
        [column("id", "bigint", False),
         column("customer_id", "bigint", False),
         column("amount", "decimal(18,2)", True)],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [{"name": "fk_orders_customer", "columns": ["customer_id"],
          "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
          "on_delete": "no_action", "on_update": "no_action",
          "cardinality": "many_to_one", "optional": False, "enforcement": "auto"}],
        [{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}],
    )
    d = {"metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                      "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "inv-1"},
         "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
         "defaults": {"enforcement": "auto", "strict_constraints": False},
         "nodes": {"entity.shop.customer": customer, "entity.shop.orders": orders}}
    return mt.manifest_from_dict(d)


PLAN = {
    "steps": [
        {"kind": "create_table", "unique_id": "entity.shop.orders",
         "relation_key": "core.orders", "classification": "additive",
         "description": "create table core.orders",
         "sql": "create table core.orders (id bigint not null)"},
    ],
    "enforcement": {
        "entity.shop.orders": {
            "pk_orders": "native",
            "fk_orders_customer": "test",
            "ck_orders_1": "native",
        }
    },
}


def test_ac_docs_004_constraints_with_plan_modes(tmp_path):
    manifest = build_manifest()
    out = tmp_path / "site"
    docs_site.generate(manifest, str(out), plan=json.loads(json.dumps(PLAN)))

    html_text = (out / "index.html").read_text(encoding="utf-8")
    root = parse(html_text)

    # #tab-changes is present, with its tab header
    assert len(find_id(root, "tab-changes")) == 1
    headers = [e for e in iter_elements(root)
               if e["tag"] == "button" and e["attrs"].get("data-tab") == "tab-changes"]
    assert len(headers) == 1
    assert text_of(headers[0]).strip() == "Changes"

    # the embedded plan
    data_scripts = find_id(root, "dmt-data")
    assert len(data_scripts) == 1
    assert data_scripts[0]["tag"] == "script"
    assert data_scripts[0]["attrs"].get("type") == "application/json"
    data = json.loads(text_of(data_scripts[0]))
    assert data["plan"] == PLAN

    # constraint rows
    tables = find_id(root, "dmt-constraints")
    assert len(tables) == 1
    tbodies = [e for e in iter_elements(tables[0]) if e["tag"] == "tbody"]
    assert len(tbodies) == 1
    rows = []
    for tr in iter_elements(tbodies[0]):
        if tr["tag"] != "tr":
            continue
        cells = [text_of(td) for td in tr["children"]
                 if isinstance(td, dict) and td["tag"] == "td"]
        rows.append(cells)

    assert rows == [
        ["entity.shop.customer", "pk_customer", "primary_key", "id", "", "-"],
        ["entity.shop.orders", "pk_orders", "primary_key", "id", "", "native"],
        ["entity.shop.orders", "fk_orders_customer", "foreign_key", "customer_id",
         "entity.shop.customer", "test"],
        ["entity.shop.orders", "ck_orders_1", "check", "amount >= 0", "", "native"],
    ]