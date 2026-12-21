# hotdocs-criterion: sha256:583ad590b61a58042bf7a3844b59670b009b10b871501366e8dacca94fc59096
import importlib.util
import json
import os
import sys
from html.parser import HTMLParser
from pathlib import Path

import docs_site


VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types():
    gen = next(p for p in Path(docs_site.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


class _PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []  # list of (tag, id)
        self.ids = set()
        self.data_tabs = []
        self.rows = []  # list of (ancestor_ids, cells)
        self._row = None
        self._row_ancestors = None
        self._cell = None
        self._script_id = None
        self._script_text = []
        self.scripts = {}

    def _attrs(self, attrs):
        return {k: (v if v is not None else "") for k, v in attrs}

    def _open(self, tag, attrs, push):
        a = self._attrs(attrs)
        el_id = a.get("id")
        if el_id:
            self.ids.add(el_id)
        if tag == "button" and "data-tab" in a:
            self.data_tabs.append(a["data-tab"])
        if tag == "tr":
            self._row = []
            self._row_ancestors = {i for (_, i) in self.stack if i}
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        if tag == "script" and push:
            self._script_id = el_id
            self._script_text = []
        if push:
            self.stack.append((tag, el_id))

    def handle_starttag(self, tag, attrs):
        self._open(tag, attrs, tag not in VOID_TAGS)

    def handle_startendtag(self, tag, attrs):
        self._open(tag, attrs, False)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append("".join(self._cell).strip())
            self._cell = None
        if tag == "tr" and self._row is not None:
            self.rows.append((self._row_ancestors, self._row))
            self._row = None
            self._row_ancestors = None
        if tag == "script":
            if self._script_id:
                self.scripts[self._script_id] = "".join(self._script_text)
            self._script_id = None
            self._script_text = []
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)
        if self.stack and self.stack[-1][0] == "script":
            self._script_text.append(data)


def _column(name, nullable=False):
    return {
        "name": name, "type": "bigint", "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, columns, primary_key, foreign_keys, checks):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key, "unique_keys": [],
        "foreign_keys": foreign_keys, "checks": checks, "indexes": [], "physical": {},
        "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict():
    customer = _node(
        "customer",
        [_column("id")],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
        [],
    )
    orders = _node(
        "orders",
        [_column("id"), _column("customer_id"), _column("amount")],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
        [{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}],
    )
    return {
        "metadata": {
            "dmt_schema_version": 1, "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "inv-1",
        },
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }


def test_ac_docs_004_plan_enforcement_modes_in_constraints_table(tmp_path):
    manifest_types = _load_manifest_types()
    manifest = manifest_types.manifest_from_dict(_manifest_dict())

    plan = {
        "steps": [{
            "kind": "add_column",
            "unique_id": "entity.shop.orders",
            "relation_key": "core.orders",
            "classification": "additive",
            "description": "add column amount to core.orders",
            "sql": "alter table core.orders add column amount bigint",
        }],
        "enforcement": {
            "entity.shop.orders": {
                "pk_orders": "native",
                "fk_orders_customer": "test",
                "ck_orders_1": "native",
            },
        },
    }
    plan_copy = json.loads(json.dumps(plan))

    out_dir = tmp_path / "site"
    written = docs_site.generate(manifest, str(out_dir), plan=plan)

    written_strs = [str(p) for p in written]
    assert written_strs == sorted(written_strs)
    index = out_dir / "index.html"
    assert index.is_file()
    assert any(os.path.abspath(p) == os.path.abspath(str(index)) for p in written_strs)

    parser = _PageParser()
    parser.feed(index.read_text(encoding="utf-8"))
    parser.close()

    # #tab-changes is present (section and tab header)
    assert "tab-changes" in parser.ids
    assert "tab-changes" in parser.data_tabs

    # the embedded plan
    assert "dmt-data" in parser.scripts
    data = json.loads(parser.scripts["dmt-data"])
    assert data["plan"] == plan_copy

    # constraint rows with modes from plan.enforcement
    constraint_rows = [cells for (anc, cells) in parser.rows if "dmt-constraints" in anc]
    body_rows = [r for r in constraint_rows if r and r[0].startswith("entity.")]
    assert body_rows == [
        ["entity.shop.customer", "pk_customer", "primary_key", "id", "", "-"],
        ["entity.shop.orders", "pk_orders", "primary_key", "id", "", "native"],
        ["entity.shop.orders", "fk_orders_customer", "foreign_key", "customer_id",
         "entity.shop.customer", "test"],
        ["entity.shop.orders", "ck_orders_1", "check", "amount >= 0", "", "native"],
    ]

    # the plan's one step in the changes table
    change_rows = [cells for (anc, cells) in parser.rows if "dmt-changes-body" in anc]
    assert change_rows == [[
        "1", "additive", "add column amount to core.orders",
        "alter table core.orders add column amount bigint",
    ]]