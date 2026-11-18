# hotdocs-criterion: sha256:4eca7332b16aa9949040cd32a8451cbbf06f0e0a684f7fc9eebed64a777b6a27
import json
import shutil
import subprocess

import pytest

import erd_viewer_interact


def _node(name):
    return {
        "id": name,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + name,
        "subject_area": "sales",
        "tags": [],
        "owner": None,
        "description": "",
        "columns": [
            {
                "name": "id",
                "type": "bigint",
                "nullable": False,
                "pk": True,
                "fk": False,
                "unique": False,
                "description": "",
                "classification": None,
            }
        ],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _edge(source, target):
    name = "fk_" + source + "_" + target
    return {
        "id": source + "|" + name,
        "source": source,
        "target": target,
        "name": name,
        "columns": [target + "_id"],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def _graph():
    names = sorted(["line", "orders", "customer", "region", "z"])
    edges = [
        _edge("line", "orders"),
        _edge("orders", "customer"),
        _edge("customer", "region"),
    ]
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": [_node(n) for n in names],
        "edges": edges,
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }


HARNESS = r"""
const fs = require("fs");
const vm = require("vm");
const scriptPath = process.argv[2];
const graphPath = process.argv[3];
const outPath = process.argv[4];

const docHandlers = {};
globalThis.location = {hash: "#focus=orders&hops=2"};
globalThis.document = {
  addEventListener(type, fn) {
    (docHandlers[type] = docHandlers[type] || []).push(fn);
  },
};

const calls = {fit: [], highlight: [], setVisible: [], center: []};
const viewerHandlers = {};
const copy = (v) => (Array.isArray(v) ? Array.from(v) : v);
const viewer = {
  fit(...a) { calls.fit.push(a.map(copy)); },
  highlight(...a) { calls.highlight.push(a.map(copy)); },
  setVisible(...a) { calls.setVisible.push(a.map(copy)); },
  center(...a) { calls.center.push(a.map(copy)); },
  on(event, fn) { (viewerHandlers[event] = viewerHandlers[event] || []).push(fn); },
};

function makeEl() {
  const el = {
    value: "",
    innerHTML: "",
    checked: false,
    listeners: [],
    focusCalls: 0,
    addEventListener(type, fn) { el.listeners.push([type, fn]); },
    focus() { el.focusCalls += 1; },
    querySelectorAll() { return []; },
  };
  return el;
}
const elements = {
  search: makeEl(),
  results: makeEl(),
  filters: makeEl(),
  detail: makeEl(),
  columnMode: makeEl(),
};

const graph = JSON.parse(fs.readFileSync(graphPath, "utf8"));
vm.runInThisContext(fs.readFileSync(scriptPath, "utf8"));

function keydown(ev) { for (const fn of docHandlers.keydown || []) fn(ev); }
function keyup(ev) { for (const fn of docHandlers.keyup || []) fn(ev); }
function select(id) { for (const fn of viewerHandlers.select || []) fn(id); }

const out = {};
DMT.createExplorer(viewer, graph, elements);
out.initialHighlights = JSON.parse(JSON.stringify(calls.highlight));
out.initialDetail = String(elements.detail.innerHTML);

keydown({key: "Shift"});
select("line");
keyup({key: "Shift"});
out.pathHighlights = JSON.parse(JSON.stringify(calls.highlight));
out.pathHash = String(globalThis.location.hash);

const fitBefore = calls.fit.length;
keydown({key: "f", target: {tagName: "DIV"}, preventDefault() {}});
out.fitBefore = fitBefore;
out.fitAfter = calls.fit.length;

const focusBefore = elements.search.focusCalls;
keydown({key: "/", target: {tagName: "DIV"}, preventDefault() {}});
out.focusBefore = focusBefore;
out.focusAfter = elements.search.focusCalls;

keydown({key: "Escape", target: {tagName: "DIV"}, preventDefault() {}});
out.escapeHash = String(globalThis.location.hash);

fs.writeFileSync(outPath, JSON.stringify(out));
"""


def test_ac_vint_006_keyboard_and_hash_state(tmp_path):
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node is not installed")

    script_path = tmp_path / "explorer.js"
    script_path.write_text(erd_viewer_interact.script(), encoding="utf-8")
    graph_path = tmp_path / "graph.json"
    graph_path.write_text(json.dumps(_graph()), encoding="utf-8")
    harness_path = tmp_path / "harness.js"
    harness_path.write_text(HARNESS, encoding="utf-8")
    out_path = tmp_path / "out.json"

    proc = subprocess.run(
        [node_bin, str(harness_path), str(script_path), str(graph_path), str(out_path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + "\n" + proc.stderr
    out = json.loads(out_path.read_text(encoding="utf-8"))

    # Restored from the hash: orders' 2-hop neighbourhood highlighted, detail shown.
    initial = out["initialHighlights"]
    assert ["customer", "line", "orders", "region"] in [c[0] for c in initial if c], initial
    assert "<h2>orders</h2>" in out["initialDetail"]

    # Shift-click on "line" highlights the shortest path orders -> line.
    path_calls = out["pathHighlights"]
    assert path_calls, "highlight was never called"
    assert path_calls[-1][0] == ["orders", "line"], path_calls[-1]
    assert "path=" in out["pathHash"]

    # "f" fits again.
    assert out["fitAfter"] > out["fitBefore"]

    # "/" focuses the search box.
    assert out["focusAfter"] > out["focusBefore"]

    # Escape clears focus and path from the hash.
    assert "focus=" not in out["escapeHash"]
    assert "path=" not in out["escapeHash"]