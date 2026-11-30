# hotdocs-criterion: sha256:e60d60d947dcdb172a85ce6c07009f1d858594843374958ff5d58ee7109a7515
import json

import erd_viewer_render


def _column(name, pk=False, fk=False):
    return {"name": name, "type": "bigint", "nullable": False, "pk": pk,
            "fk": fk, "unique": False, "description": "", "classification": None}


def _node(node_id, columns):
    return {"id": node_id, "name": node_id, "schema": "core", "database": None,
            "package": "shop", "resource_type": "entity",
            "relation_key": "core." + node_id, "subject_area": "sales",
            "tags": [], "owner": None, "description": "", "columns": columns,
            "change": None, "dbt": {"sources": [], "models": []}}


def _layout(mode):
    return {"direction": "LR", "column_mode": mode,
            "positions": {"a": {"x": 0, "y": 0, "w": 240, "h": 64, "layer": 0},
                          "b": {"x": 400, "y": 256, "w": 240, "h": 64, "layer": 1}},
            "routes": {"a|fk_a_b": [[240, 32], [320, 32], [320, 288], [400, 288]]},
            "width": 640, "height": 320}


def _data():
    graph = {
        "nodes": [_node("a", [_column("id", pk=True), _column("b_id", fk=True)]),
                  _node("b", [_column("id", pk=True)])],
        "edges": [{"id": "a|fk_a_b", "source": "a", "target": "b",
                   "name": "fk_a_b", "columns": ["b_id"],
                   "referenced_columns": ["id"], "cardinality": "many_to_one",
                   "optional": False, "mode": None, "change": None}],
        "subject_areas": ["sales"], "schemas": ["core"], "packages": ["shop"],
    }
    return {"graph": graph,
            "layouts": {"keys": _layout("keys"), "all": _layout("all"),
                        "none": _layout("none")}}


def _page_html(data):
    classic = (
        'document.addEventListener("dmt:select", (e) => {'
        ' document.querySelector("#log").textContent += JSON.stringify(e.detail) + "\\n"; });\n'
        'window.send = (d) => document.dispatchEvent(new CustomEvent("dmt:viewer", {detail: d}));\n'
        'window.size = (w, h) => { const s = document.querySelector("#dmt-erd").style;'
        ' s.width = w + "px"; s.height = h + "px"; };\n'
    )
    buttons = (
        '<button id="hl" onclick=\'send({type: "highlight", ids: ["a"]})\'>hl</button>\n'
        '<button id="fit" onclick=\'send({type: "fit"})\'>fit</button>\n'
        '<button id="small" onclick=\'size(360, 200)\'>small</button>\n'
        '<button id="ex" onclick=\'document.dispatchEvent(new CustomEvent("dmt:export"))\'>ex</button>\n'
    )
    return (
        "<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\">\n<style>"
        + erd_viewer_render.stylesheet()
        + "\n#dmt-erd{width:720px;height:400px}</style></head><body>\n"
        + '<div id="dmt-erd"></div>\n'
        + '<pre id="log"></pre>\n'
        + '<script type="application/json" id="dmt-data">'
        + json.dumps(data)
        + "</script>\n"
        + "<script>\n" + classic + "</script>\n"
        + buttons
        + '<script type="module">\n'
        + erd_viewer_render.asset_text()
        + "\ninit(document);\n</script>\n</body></html>\n"
    )


def test_ac_vren_008(browser, tmp_path):
    page_path = tmp_path / "page.html"
    page_path.write_text(_page_html(_data()), encoding="utf-8")
    page = browser.open(page_path, width=1280, height=800)

    g = page.find(css=".dmt-viewer > g")
    viewer = page.find(css=".dmt-viewer")
    host = page.find(css="#dmt-erd")

    assert page.console_errors() == []
    assert page.blocked_requests() == []
    assert "dmt-viewer-host" in (host.attribute("class") or "")
    assert viewer.attribute("width") == "720"
    assert viewer.attribute("height") == "400"
    assert g.attribute("transform") == "translate(40 40) scale(1)"
    assert page.find(css=".dmt-node").count() == 2
    assert page.find(css=".dmt-edge").count() == 1

    mini = page.find(css=".dmt-minimap").box()
    hbox = host.box()
    m_right = mini["x"] + mini["width"]
    m_bottom = mini["y"] + mini["height"]
    h_right = hbox["x"] + hbox["width"]
    h_bottom = hbox["y"] + hbox["height"]
    assert mini["x"] >= hbox["x"]
    assert mini["y"] >= hbox["y"]
    assert m_right <= h_right
    assert m_bottom <= h_bottom
    assert h_right - m_right <= 12
    assert h_bottom - m_bottom <= 12

    page.find(css="button#small").click()
    assert viewer.attribute("width") == "360"
    assert viewer.attribute("height") == "200"
    assert g.attribute("transform") == "translate(60 40) scale(0.375)"

    viewer.drag_by(30, 10)
    page.find(css="button#fit").click()
    assert g.attribute("transform") == "translate(60 40) scale(0.375)"

    node_a = page.find(css='.dmt-node[data-id="a"]')
    node_a.click()
    node_a.click(modifiers=("Shift",))
    assert page.find(css="#log").text() == (
        '{"id":"a","shift":false}\n{"id":"a","shift":true}'
    )

    page.find(css="button#hl").click()
    assert "dmt-highlight" in (page.find(css='.dmt-node[data-id="a"]').attribute("class") or "")
    assert "dmt-dim" in (page.find(css='.dmt-node[data-id="b"]').attribute("class") or "")

    page.find(css="button#ex").click()
    downloads = page.downloads()
    assert len(downloads) == 1
    assert downloads[0].name == "erd.svg"
    text = downloads[0].read_text(encoding="utf-8")
    assert text.startswith('<svg xmlns="http://www.w3.org/2000/svg"')

    assert page.console_errors() == []