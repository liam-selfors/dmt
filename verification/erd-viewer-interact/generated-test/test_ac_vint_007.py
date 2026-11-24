# hotdocs-criterion: sha256:c9bf085c2d2b48481a77b4bf291fcb81cc7ca214c2ed96b5d31f576c4af04622
import copy

import pytest

import erd_viewer_interact


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _col(name, type_, nullable, pk=False, fk=False, unique=False, classification=None):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "pk": pk,
        "fk": fk,
        "unique": unique,
        "description": "",
        "classification": classification,
    }


def _node(id_, schema, columns, description="", subject_area="sales", models=None):
    return {
        "id": id_,
        "name": id_,
        "schema": schema,
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": schema + "." + id_,
        "subject_area": subject_area,
        "tags": [],
        "owner": None,
        "description": description,
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": list(models or [])},
    }


def _edge(source, target, name, columns, cardinality="many_to_one"):
    return {
        "id": source + "|" + name,
        "source": source,
        "target": target,
        "name": name,
        "columns": columns,
        "referenced_columns": ["id"],
        "cardinality": cardinality,
        "optional": False,
        "mode": None,
        "change": None,
    }


G = {
    "nodes": [
        _node("audit", "ops", [_col("id", "bigint", False, pk=True)], subject_area="ops"),
        _node(
            "customer",
            "core",
            [
                _col("id", "bigint", False, pk=True),
                _col("region_id", "bigint", True, fk=True),
                _col("email", "text", True, unique=True, classification="pii"),
            ],
            description="Customers",
        ),
        _node(
            "line",
            "core",
            [
                _col("id", "bigint", False, pk=True),
                _col("order_id", "bigint", False, fk=True),
            ],
        ),
        _node(
            "orders",
            "core",
            [
                _col("id", "bigint", False, pk=True),
                _col("customer_id", "bigint", False, fk=True),
            ],
            description="Orders <placed>",
            models=["model.shop.fct_orders"],
        ),
        _node("region", "core", [_col("id", "bigint", False, pk=True)], subject_area="geo"),
    ],
    "edges": [
        _edge("customer", "region", "fk_customer_region", ["region_id"]),
        _edge("line", "orders", "fk_line_orders", ["order_id"]),
        _edge("orders", "customer", "fk_orders_customer", ["customer_id"]),
    ],
    "subject_areas": ["geo", "ops", "sales"],
    "schemas": ["core", "ops"],
    "packages": ["shop"],
}


def _node_by_id(id_):
    return next(n for n in G["nodes"] if n["id"] == id_)


@pytest.fixture
def run(asset_runner):
    return asset_runner("static/explorer.js")


@pytest.fixture
def S(run):
    result = run(
        "reduce",
        [run("initialState", []), {"type": "load", "hash": "#focus=orders&hops=2"}, G],
    )
    return field(result, "state")


def D(run, id_):
    return run("detailHtml", [_node_by_id(id_), G])


def _reduce(run, S, event):
    before = copy.deepcopy(S)
    result = run("reduce", [S, event, G])
    assert S == before
    return field(result, "state"), field(result, "effects")


def test_shift_select_builds_path(run, S):
    state, effects = _reduce(run, S, {"type": "select", "id": "line", "shift": True})
    assert effects == [
        {"type": "viewer", "event": {"type": "highlight", "ids": ["orders", "line"]}},
        {"type": "hash", "value": "#focus=orders&hops=2&path=orders,line"},
    ]
    assert field(state, "path") == ["orders", "line"]


def test_shift_select_same_as_selected_shows_detail(run, S):
    state, effects = _reduce(run, S, {"type": "select", "id": "orders", "shift": True})
    assert effects == [{"type": "detail", "html": D(run, "orders")}]


def test_plain_select_shows_detail(run, S):
    state, effects = _reduce(run, S, {"type": "select", "id": "region", "shift": False})
    assert effects == [{"type": "detail", "html": D(run, "region")}]
    assert field(state, "selected") == "region"
    assert field(state, "path") == []


def test_select_unknown_id_ignored(run, S):
    state, effects = _reduce(run, S, {"type": "select", "id": "zz", "shift": True})
    assert effects == []
    assert state == S


def test_escape_resets(run, S):
    state, effects = _reduce(run, S, {"type": "key", "key": "Escape", "tag": "DIV"})
    assert effects == [
        {"type": "viewer", "event": {"type": "highlight", "ids": []}},
        {"type": "searchText", "text": ""},
        {"type": "results", "html": ""},
        {"type": "hash", "value": "#"},
    ]
    assert state == {"focus": None, "hops": 2, "q": "", "path": [], "selected": None}


def test_other_keys(run, S):
    _, effects = _reduce(run, S, {"type": "key", "key": "/", "tag": "DIV"})
    assert effects == [{"type": "focusSearch"}]
    _, effects = _reduce(run, S, {"type": "key", "key": "f", "tag": "DIV"})
    assert effects == [{"type": "viewer", "event": {"type": "fit"}}]
    _, effects = _reduce(run, S, {"type": "key", "key": "f", "tag": "INPUT"})
    assert effects == []
    _, effects = _reduce(run, S, {"type": "key", "key": "x", "tag": "DIV"})
    assert effects == []


def test_filters_by_schema(run, S):
    _, effects = _reduce(run, S, {"type": "filters", "filters": {"schemas": ["core"]}})
    assert effects == [
        {
            "type": "viewer",
            "event": {"type": "visible", "ids": ["customer", "line", "orders", "region"]},
        }
    ]


def test_empty_filters_clear_visibility(run, S):
    _, effects = _reduce(
        run,
        S,
        {
            "type": "filters",
            "filters": {
                "schemas": [],
                "tags": [],
                "subjectAreas": [],
                "packages": [],
                "changedOnly": False,
            },
        },
    )
    assert effects == [{"type": "viewer", "event": {"type": "visible", "ids": None}}]


def test_column_mode(run, S):
    _, effects = _reduce(run, S, {"type": "columnMode", "mode": "all"})
    assert effects == [{"type": "viewer", "event": {"type": "columnMode", "mode": "all"}}]


def test_unknown_event(run, S):
    state, effects = _reduce(run, S, {"type": "bogus"})
    assert effects == []
    assert state == S