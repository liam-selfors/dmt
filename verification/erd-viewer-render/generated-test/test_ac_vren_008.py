# hotdocs-criterion: sha256:7b323917c302f18185562f738b4f4ebb90616250d8fa61b3f80b8d62c6f76e83
"""AC-VREN-008: init(document) on a sized host draws, fits, resizes, answers
drag, clicks, dmt:viewer and dmt:export events, with no console error.

AC-VREN-004's data and AC-VREN-005's edge and routes are not part of this
bundle. The data below is a two-node, one-edge scene chosen to agree with
every number the criterion states: a "keys" layout of 640 x 320, so that at
720 x 400 the fit is translate(40 40) scale(1), and at 360 x 200 it is
translate(60 40) scale(0.375).
"""

import json

import erd_viewer_render


def _column(name, type_, pk=False, fk=False, unique=False, nullable=True):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "pk": pk,
        "fk": fk,
        "unique": unique,
        "description": "",
        "classification": None,
    }


def _node(node_id, name, subject_area, columns):
    return {
        "id": node_id,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + name,
        "subject_area": subject_area,
        "tags": [],
        "owner": None,
        "description": "",
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _layout(column_mode, h_a, h_b):
    return {
        "direction": "LR",
        "column_mode": column_mode,
        "positions": {
            "a": {"x": 400, "y": 0, "w": 240, "h": h_a, "layer": 1},
            "b": {"x": 0, "y": 320 - h_b, "w": 240, "h": h_b, "layer": 0},
        },
        "routes": {
            "a|fk_a_b": [
                [400, h_a // 2],
                [320, h_a // 2],
                [320, 320 - h_b + h_b // 2],
                [240, 320 - h_b + h_b // 2],
            ],
        },
        "width": 640,
        "height": 320,
    }


def _data():
    graph = {
        "nodes": [
            _node(
                "a",
                "a",
                "sales",
                [
                    _column("id", "bigint", pk=True, nullable=False),
                    _column("b_id", "bigint", fk=True, nullable=False),
                    _column("note", "string"),
                ],
            ),
            _node(
                "b",
                "b",
                "sales",
                [
                    _column("id", "bigint", pk=True, nullable=False),
                    _column("label", "string"),
                ],
            ),
        ],
        "edges": [
            {
                "id": "a|fk_a_b",
                "source": "a",
                "target": "b",
                "name": "fk_a_b",
                "columns": ["b_id"],
                "referenced_columns": ["id"],
                "cardinality": "many_to_one",
                "optional": False,
                "mode": None,
                "change": None,
            }
        ],
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }
    return {
        "graph": graph,
        "layouts": {
            "keys": _layout("keys", 72, 54),
            "all": _layout("all", 90, 72),
            "none": _layout("none", 36, 36),
        },
    }


def _write_page(tmp_path, data):
    listener = (
        "document.addEventListener(\"dmt:select\", (e) => {\n"
        "  document.querySelector(\"#log\").textContent += JSON.stringify(e.detail) + \"\\n\";\n"
        "});\n"
        "window.send = (d) => document.dispatchEvent(new CustomEvent(\"dmt:viewer\", {detail: d}));\n"
        "window.size = (w, h) => { const s = document.querySelector(\"#dmt-erd\").style; "
        "s.width = w + \"px\"; s.height = h + \"px\"; };\n"
    )
    html = (
        "<!DOCTYPE html>\n<html>\n<head>\n<meta charset=\"utf-8\">\n"
        "<style>\n"
        + erd_viewer_render.stylesheet()
        + "\n#dmt-erd{width:720px;height:400px}\n"
        + "</style>\n</head>\n<body>\n"
        + "<div id=\"dmt-erd\"></div>\n"
        + "<pre id=\"log\"></pre>\n"
        + "<script type=\"application/json\" id=\"dmt-data\">"
        + json.dumps(data)
        + "</script>\n"
        + "<script>\n"
        + listener
        + "</script>\n"
        + "<button id=\"hl\" onclick='send({type: \"highlight\", ids: [\"a\"]})'>hl</button>\n"
        + "<button id=\"fit\" onclick='send({type: \"fit\"})'>fit</button>\n"
        + "<button id=\"small\" onclick='size(360, 200)'>small</button>\n"
        + "<button id=\"ex\" onclick='document.dispatchEvent(new CustomEvent(\"dmt:export\"))'>ex</button>\n"
        + "<script type=\"module\">\n"
        + erd_viewer_render.asset_text()
        + "\ninit(document);\n"
        + "</script>\n"
        + "</body>\n</html>\n"
    )
    path = tmp_path / "page.html"
    path.write_text(html, encoding="utf-8")
    return path


def test_ac_vren_008_viewer_page_in_browser(tmp_path, browser):
    page_path = _write_page(tmp_path, _data())
    page = browser.open(page_path, width=1280, height=800)
    G = "css=.dmt-viewer > g"
    g_css = G[len("css="):]

    # Initial draw at the host's size, fitted.
    assert page.console_errors() == []
    assert page.blocked_requests() == []
    host_class = page.find(css="#dmt-erd").attribute("class")
    assert host_class is not None and "dmt-viewer-host" in host_class
    viewer = page.find(css=".dmt-viewer")
    assert viewer.attribute("width") == "720"
    assert viewer.attribute("height") == "400"
    assert page.find(css=g_css).attribute("transform") == "translate(40 40) scale(1)"
    assert page.find(css=".dmt-node").count() == 2
    assert page.find(css=".dmt-edge").count() == 1

    # Minimap inside the host's bottom-right corner.
    mbox = page.find(css=".dmt-minimap").box()
    hbox = page.find(css="#dmt-erd").box()
    m_right = mbox["x"] + mbox["width"]
    m_bottom = mbox["y"] + mbox["height"]
    h_right = hbox["x"] + hbox["width"]
    h_bottom = hbox["y"] + hbox["height"]
    assert mbox["x"] >= hbox["x"]
    assert mbox["y"] >= hbox["y"]
    assert m_right <= h_right
    assert m_bottom <= h_bottom
    assert h_right - m_right <= 12
    assert h_bottom - m_bottom <= 12

    # Resizing the host refits while fitted.
    page.find(css="button#small").click()
    viewer = page.find(css=".dmt-viewer")
    assert viewer.attribute("width") == "360"
    assert viewer.attribute("height") == "200"
    assert page.find(css=g_css).attribute("transform") == "translate(60 40) scale(0.375)"

    # Drag, then fit, returns to the fitted transform.
    page.find(css=".dmt-viewer").drag_by(30, 10)
    page.find(css="button#fit").click()
    assert page.find(css=g_css).attribute("transform") == "translate(60 40) scale(0.375)"

    # Node clicks dispatch dmt:select.
    node_a = page.find(css='.dmt-node[data-id="a"]')
    node_a.click()
    page.find(css='.dmt-node[data-id="a"]').click(modifiers=("Shift",))
    assert page.find(css="#log").text() == (
        "{\"id\":\"a\",\"shift\":false}\n{\"id\":\"a\",\"shift\":true}"
    )

    # Highlight through dmt:viewer.
    page.find(css="button#hl").click()
    cls_a = page.find(css='.dmt-node[data-id="a"]').attribute("class")
    cls_b = page.find(css='.dmt-node[data-id="b"]').attribute("class")
    assert cls_a is not None and "dmt-highlight" in cls_a
    assert cls_b is not None and "dmt-dim" in cls_b

    # Export downloads erd.svg.
    page.find(css="button#ex").click()
    downloads = page.downloads()
    assert len(downloads) == 1
    assert downloads[0].name == "erd.svg"
    text = downloads[0].read_text(encoding="utf-8")
    assert text.startswith("<svg xmlns=\"http://www.w3.org/2000/svg\"")

    assert page.console_errors() == []