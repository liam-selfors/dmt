# hotdocs-criterion: sha256:91fbeef21aec627dbd6f8c3f29ae089db8e368c42117da6947c7fdfaa25595eb
"""AC-DOCS-003: static/page.js rowsHidden and tabState return exactly what the interface states."""

import docs_site  # noqa: F401


ROWS = [["entity.shop.orders", "id"], ["entity.shop.customer", "Email"]]
TAB_IDS = ["tab-diagram", "tab-dictionary", "tab-constraints"]


def test_rows_hidden_trimmed_lowercased_match(asset_runner):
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


def test_tab_state_unknown_clicked_falls_back_to_first(asset_runner):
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