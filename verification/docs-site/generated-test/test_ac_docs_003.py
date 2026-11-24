# hotdocs-criterion: sha256:28ced795f7e9065b9e70de22636925116a398335ff0961ab15e1d33c7b2ea17c
import docs_site


ROWS = [["entity.shop.orders", "id"], ["entity.shop.customer", "Email"]]
TAB_IDS = ["tab-diagram", "tab-dictionary", "tab-constraints"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_module_imports():
    assert docs_site is not None


def test_rows_hidden_trimmed_lowercased_text(asset_runner):
    run = asset_runner("static/page.js")
    assert run("rowsHidden", [ROWS, " EMAIL "]) == [True, False]


def test_rows_hidden_empty_text_hides_nothing(asset_runner):
    run = asset_runner("static/page.js")
    assert run("rowsHidden", [ROWS, ""]) == [False, False]


def test_rows_hidden_no_match_hides_all(asset_runner):
    run = asset_runner("static/page.js")
    assert run("rowsHidden", [ROWS, "zz"]) == [True, True]


def test_tab_state_clicked_tab_active(asset_runner):
    run = asset_runner("static/page.js")
    result = run("tabState", [TAB_IDS, "tab-dictionary"])
    assert result == {
        "active": {
            "tab-diagram": False,
            "tab-dictionary": True,
            "tab-constraints": False,
        },
        "hidden": {
            "tab-diagram": True,
            "tab-dictionary": False,
            "tab-constraints": True,
        },
    }


def test_tab_state_unknown_clicked_falls_back_to_first(asset_runner):
    run = asset_runner("static/page.js")
    result = run("tabState", [TAB_IDS, "nope"])
    assert result == {
        "active": {
            "tab-diagram": True,
            "tab-dictionary": False,
            "tab-constraints": False,
        },
        "hidden": {
            "tab-diagram": False,
            "tab-dictionary": True,
            "tab-constraints": True,
        },
    }
    active = field(result, "active")
    hidden = field(result, "hidden")
    assert [k for k, v in active.items() if v] == ["tab-diagram"]
    assert [k for k, v in hidden.items() if not v] == ["tab-diagram"]