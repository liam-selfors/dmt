# hotdocs-criterion: sha256:23af613c12f136f488ed1eb22bf68c522881e2634b0caad4c703b7bb52f12e8a
"""AC-VREN-008: init(document) on a sized host draws, fits, resizes, selects,
highlights and exports, with no console error."""

import json

import erd_viewer_render


def _node(node_id, name):
    return {
        "id": node_id,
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


def _layout(mode):
    return {
        "direction": "LR",
        "column_mode": mode,
        "positions": {
            "a": {"x": 0, "y": 0, "w": 240, "h": 54, "layer": 0},
            "b": {"x": 400, "y": 266, "w": 240, "h": 54, "layer": 1},
        },
        "routes": {
            "a|fk_a_b": [[240, 27], [320, 27], [320, 293], [400, 293]],
        },
        "width": 640,
        "height": 320,
    }


D = {
    "graph": {
        "nodes": [_node("a", "orders"), _node("b", "customer")],
        "edges": [
            {
                "id": "a|fk_a_b",
                "source": "a",
                "target": "b",
                "name": "fk_a_b",
                "columns": ["customer_id"],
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
    },
    "layouts": {"keys": _layout("keys"), "all": _layout("all"), "none": _layout("none")},
}


def _write_page(tmp_path):
    classic = (
        'document.addEventListener("dmt:select", (e) => {'
        ' document.querySelector("#log").textContent += JSON.stringify(e.detail) + "\\n"; });\n'
        'window.send = (d) => document.dispatchEvent(new CustomEvent("dmt:viewer", {detail: d}));\n'
        'window.size = (w, h) => { const s = document.querySelector("#dmt-erd").style;'
        ' s.width = w + "px"; s.height = h + "px"; };\n'
    )
    html = (
        "<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\">\n"
        + "<style>"
        + erd_viewer_render.stylesheet()
        + "\n#dmt-erd{width:720px;height:400px}</style>\n"
        + "</head><body>\n"
        + '<div id="dmt-erd"></div>\n'
        + '<pre id="log"></pre>\n'
        + '<script type="application/json" id="dmt-data">'
        + json.dumps(D)
        + "</script>\n"
        + "<script>\n"
        + classic
        + "</script>\n"
        + '<button id="hl" onclick=\'send({type: "highlight", ids: ["a"]})\'>hl</button>\n'
        + '<button id="fit" onclick=\'send({type: "fit"})\'>fit</button>\n'
        + '<button id="small" onclick=\'size(360, 200)\'>small</button>\n'
        + '<button id="ex" onclick=\'document.dispatchEvent(new CustomEvent("dmt:export"))\'>ex</button>\n'
        + '<script type="module">\n'
        + erd_viewer_render.asset_text()
        + "\ninit(document);\n</script>\n"
        + "</body></html>\n"
    )
    path = tmp_path / "page.html"
    path.write_text(html, encoding="utf-8")
    return path


def test_ac_vren_008(browser, tmp_path):
    path = _write_page(tmp_path)
    page = browser.open(path, width=1280, height=800)

    G = "css=.dmt-viewer > g"

    def g_transform():
        return page.find(css=".dmt-viewer > g").attribute("transform")

    assert page.console_errors() == []
    assert page.blocked_requests() == []
    host_class = page.find(css="#dmt-erd").attribute("class")
    assert host_class is not None and "dmt-viewer-host" in host_class
    viewer = page.find(css=".dmt-viewer")
    assert viewer.attribute("width") == "720"
    assert viewer.attribute("height") == "400"
    assert g_transform() == "translate(40 40) scale(1)", G
    assert page.find(css=".dmt-node").count() == 2
    assert page.find(css=".dmt-edge").count() == 1

    mm = page.find(css=".dmt-minimap").box()
    host = page.find(css="#dmt-erd").box()
    mm_right = mm["x"] + mm["width"]
    mm_bottom = mm["y"] + mm["height"]
    host_right = host["x"] + host["width"]
    host_bottom = host["y"] + host["height"]
    assert mm["x"] >= host["x"]
    assert mm["y"] >= host["y"]
    assert mm_right <= host_right
    assert mm_bottom <= host_bottom
    assert host_right - mm_right <= 12
    assert host_bottom - mm_bottom <= 12

    page.find(css="button#small").click()
    viewer = page.find(css=".dmt-viewer")
    assert viewer.attribute("width") == "360"
    assert viewer.attribute("height") == "200"
    assert g_transform() == "translate(60 40) scale(0.375)"

    page.find(css=".dmt-viewer").drag_by(30, 10)
    page.find(css="button#fit").click()
    assert g_transform() == "translate(60 40) scale(0.375)"

    page.find(css='.dmt-node[data-id="a"]').click()
    page.find(css='.dmt-node[data-id="a"]').click(modifiers=("Shift",))
    assert page.find(css="#log").text() == (
        '{"id":"a","shift":false}\n{"id":"a","shift":true}'
    )

    page.find(css="button#hl").click()
    a_class = page.find(css='.dmt-node[data-id="a"]').attribute("class")
    b_class = page.find(css='.dmt-node[data-id="b"]').attribute("class")
    assert a_class is not None and "dmt-highlight" in a_class
    assert b_class is not None and "dmt-dim" in b_class

    page.find(css="button#ex").click()
    downloads = page.downloads()
    assert len(downloads) == 1
    assert downloads[0].name == "erd.svg"
    text = downloads[0].read_text(encoding="utf-8")
    assert text.startswith('<svg xmlns="http://www.w3.org/2000/svg"')

    assert page.console_errors() == []