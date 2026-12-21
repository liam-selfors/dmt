# hotdocs-criterion: sha256:028b550fb04a19241ed801b462e50659f0bdab1e926c8f74dcddd5041f980c99
"""CS-ERD-003: the generated docs page shows an interactive ERD that can be
searched, focused and exported to SVG, offline in a browser."""

import json
import time
from pathlib import Path

import docs_task


def _write_project(project_dir):
    project_dir = Path(project_dir)
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(project_dir / "dev.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    model = (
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
        + "        references: \"ref('customer')\"\n"
    )
    (models / "shop.yml").write_text(model, encoding="utf-8")
    return project_dir


def _wait_for_downloads(page, timeout=5.0):
    deadline = time.monotonic() + timeout
    downloads = page.downloads()
    while not downloads and time.monotonic() < deadline:
        time.sleep(0.1)
        downloads = page.downloads()
    return downloads


def test_cs_erd_003_interactive_erd_search_focus_and_export(tmp_path, browser):
    project_dir = _write_project(tmp_path / "proj")

    rc = docs_task.main(
        [
            "docs",
            "generate",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    assert rc == 0

    index = project_dir / "target" / "docs" / "index.html"
    assert index.is_file()

    page = browser.open(index, width=1280, height=800)

    # The diagram: two entities, one foreign key.
    assert page.find(css="#dmt-erd .dmt-node").count() == 2
    assert page.find(css="#dmt-erd .dmt-edge").count() == 1
    assert page.console_errors() == []
    assert page.blocked_requests() == []

    # Search, then focus the first result.
    page.find(css="#dmt-search").fill("orders")
    first = page.find(css=".dmt-result").nth(0)
    assert first.text() == "orders"
    first.click()
    assert page.find(css="#dmt-detail h2").text() == "orders"

    # Export the diagram as SVG.
    page.find(role="button", name="Export SVG").click()
    downloads = _wait_for_downloads(page)
    assert [Path(p).name for p in downloads] == ["erd.svg"]

    assert page.console_errors() == []
    assert page.blocked_requests() == []