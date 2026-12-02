# hotdocs-criterion: sha256:5713a03fbbe69a5db5872f8fb731d8f8b6f1eae2d90c37bd148d2b8c16428fd3
"""CS-ERD-003: the generated docs site shows an interactive ERD that can be
searched, focused and exported to SVG, offline and without console errors."""

import time
from pathlib import Path

import docs_task


def _write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" "config-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(project_dir / "dev.duckdb")) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    (project_dir / "models" / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: \"ref('customer')\"\n",
        encoding="utf-8",
    )
    return project_dir


def _wait_for_downloads(page, timeout=5.0):
    deadline = time.monotonic() + timeout
    downloads = page.downloads()
    while not downloads and time.monotonic() < deadline:
        time.sleep(0.1)
        downloads = page.downloads()
    return downloads


def test_cs_erd_003_docs_site_explore_and_export(browser, tmp_path):
    project_dir = _write_project(tmp_path / "shop")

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

    assert page.find(css="#dmt-erd .dmt-node").count() == 2
    assert page.find(css="#dmt-erd .dmt-edge").count() == 1
    assert page.console_errors() == []
    assert page.blocked_requests() == []

    page.find(css="#dmt-search").fill("orders")
    first = page.find(css=".dmt-result").nth(0)
    assert first.text() == "orders"
    first.click()
    assert page.find(css="#dmt-detail h2").text() == "orders"

    page.find(role="button", name="Export SVG").click()
    downloads = _wait_for_downloads(page)
    assert [Path(p).name for p in downloads] == ["erd.svg"]

    assert page.console_errors() == []
    assert page.blocked_requests() == []