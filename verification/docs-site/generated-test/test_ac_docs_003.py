# hotdocs-criterion: sha256:5115b09589c8efeb740036884705343a497c8a294f8a1527ea58645524596312
import docs_site


ROWS = [["entity.shop.orders", "id"], ["entity.shop.customer", "Email"]]
TAB_IDS = ["tab-diagram", "tab-dictionary", "tab-constraints"]


def test_module_imported():
    assert docs_site is not None


def test_rows_hidden_trimmed_case_insensitive_match(asset_runner):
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


def test_exports_do_not_change_arguments(asset_runner):
    run = asset_runner("static/page.js")
    rows = [["entity.shop.orders", "id"], ["entity.shop.customer", "Email"]]
    ids = ["tab-diagram", "tab-dictionary", "tab-constraints"]
    run("rowsHidden", [rows, " EMAIL "])
    run("tabState", [ids, "tab-dictionary"])
    assert rows == ROWS
    assert ids == TAB_IDS