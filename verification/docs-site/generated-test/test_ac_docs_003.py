# hotdocs-criterion: sha256:4fac9b92c7652052cfcd9e2f55469fccf1c7882afcfcc0d78f924b41d7ac2c65
"""AC-DOCS-003: static/page.js rowsHidden and tabState return exactly what the interface states."""

import docs_site  # noqa: F401  (component under test; the asset is exercised via asset_runner)


ROWS = [["entity.shop.orders", "id"], ["entity.shop.customer", "Email"]]
TAB_IDS = ["tab-diagram", "tab-dictionary", "tab-constraints"]


def test_rows_hidden_trims_and_lowercases_filter_text(asset_runner):
    run = asset_runner("static/page.js")
    assert run("rowsHidden", [ROWS, " EMAIL "]) == [True, False]


def test_rows_hidden_empty_text_hides_nothing(asset_runner):
    run = asset_runner("static/page.js")
    assert run("rowsHidden", [ROWS, ""]) == [False, False]


def test_rows_hidden_unmatched_text_hides_every_row(asset_runner):
    run = asset_runner("static/page.js")
    assert run("rowsHidden", [ROWS, "zz"]) == [True, True]


def test_tab_state_clicked_tab_is_the_only_active_and_shown(asset_runner):
    run = asset_runner("static/page.js")
    assert run("tabState", [TAB_IDS, "tab-dictionary"]) == {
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


def test_tab_state_unknown_click_falls_back_to_first_tab(asset_runner):
    run = asset_runner("static/page.js")
    assert run("tabState", [TAB_IDS, "nope"]) == {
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


def test_exports_do_not_change_their_arguments(asset_runner):
    run = asset_runner("static/page.js")
    rows = [list(r) for r in ROWS]
    ids = list(TAB_IDS)
    run("rowsHidden", [rows, " EMAIL "])
    run("tabState", [ids, "tab-dictionary"])
    assert rows == ROWS
    assert ids == TAB_IDS