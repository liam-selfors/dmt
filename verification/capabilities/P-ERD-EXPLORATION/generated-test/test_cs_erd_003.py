# hotdocs-criterion: sha256:eabf15abd5a07a6cf1d647ebf69aa99a98be4bd85de44c3e0bfcef5c5f82b631
"""CS-ERD-003: the generated docs page shows an interactive ERD that can be
searched, focused and exported as SVG, in a browser with no network."""

import time
from pathlib import Path

import dbt_importer
import docs_server
import docs_site
import docs_task
import erd_exporters
import erd_graph
import erd_layout
import erd_viewer_interact
import erd_viewer_render


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir(parents=True, exist_ok=True)
    (models / "shop.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        references: " + repr("ref('customer')") + "\n",
        encoding="utf-8",
    )


def _wait_for_downloads(page, timeout=5.0):
    deadline = time.monotonic() + timeout
    downloads = page.downloads()
    while not downloads and time.monotonic() < deadline:
        time.sleep(0.1)
        downloads = page.downloads()
    return downloads


def test_cs_erd_003_docs_page_erd_search_focus_and_export(tmp_path, browser):
    project_dir = tmp_path / "project"
    _write_project(project_dir)

    code = docs_task.main(
        [
            "docs",
            "generate",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    assert code == 0

    index = project_dir / "target" / "docs" / "index.html"
    assert index.is_file()

    page = browser.open(index, width=1280, height=800)

    # Then: 2 nodes, 1 edge, no console error, no blocked request.
    assert page.find(css="#dmt-erd .dmt-node").count() == 2
    assert page.find(css="#dmt-erd .dmt-edge").count() == 1
    assert page.console_errors() == []
    assert page.blocked_requests() == []

    # And: search for "orders", first result reads "orders"; choosing it
    # shows "orders" in the detail panel heading.
    page.find(css="#dmt-search").fill("orders")
    first_result = page.find(css=".dmt-result").nth(0)
    assert first_result.text() == "orders"
    first_result.click()
    assert page.find(css="#dmt-detail h2").text() == "orders"

    # And: Export SVG downloads erd.svg.
    page.find(role="button", name="Export SVG").click()
    downloads = _wait_for_downloads(page)
    names = [Path(p).name for p in downloads]
    assert names == ["erd.svg"]
    assert Path(downloads[0]).is_file()

    assert page.console_errors() == []
    assert page.blocked_requests() == []