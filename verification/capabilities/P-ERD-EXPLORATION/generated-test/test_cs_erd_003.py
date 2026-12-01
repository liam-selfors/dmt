# hotdocs-criterion: sha256:6b01ef1248c26de3c75f5a63f9049e3cbb4ec8f1db78e7eddb3d48f7ef5c20b5
"""CS-ERD-003: the generated docs page shows an interactive ERD that can be
searched, focused and exported, offline, without console errors."""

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


def write_project(project_dir):
    project_dir = Path(project_dir)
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
    models.mkdir(exist_ok=True)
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
        + "        references: \"ref('customer')\"\n",
        encoding="utf-8",
    )
    return project_dir


def run_dmt(argv, project_dir):
    full = list(argv) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    return docs_task.main(full)


def test_cs_erd_003_docs_page_explore_and_export(tmp_path, browser):
    project_dir = write_project(tmp_path / "project")

    code = run_dmt(["docs", "generate"], project_dir)
    assert code == 0

    index = project_dir / "target" / "docs" / "index.html"
    assert index.is_file()

    page = browser.open(index, width=1280, height=800)

    # The diagram shows both entities and the single foreign key.
    assert page.find(css="#dmt-erd .dmt-node").count() == 2
    assert page.find(css="#dmt-erd .dmt-edge").count() == 1
    assert page.console_errors() == []
    assert page.blocked_requests() == []

    # Searching for "orders" lists it first; choosing it shows its details.
    page.find(css="#dmt-search").fill("orders")
    first = page.find(css=".dmt-result").nth(0)
    assert first.text() == "orders"
    first.click()
    assert page.find(css="#dmt-detail h2").text() == "orders"

    # Exporting downloads erd.svg.
    page.find(role="button", name="Export SVG").click()
    deadline = time.monotonic() + 5.0
    downloads = page.downloads()
    while not downloads and time.monotonic() < deadline:
        time.sleep(0.1)
        downloads = page.downloads()
    names = [Path(p).name for p in downloads]
    assert names == ["erd.svg"]

    assert page.console_errors() == []
    assert page.blocked_requests() == []