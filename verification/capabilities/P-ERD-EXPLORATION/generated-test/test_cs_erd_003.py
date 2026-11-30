# hotdocs-criterion: sha256:2ab9a5801d38644b0ebc0175e8fc4613425bc0214983da171bc142d95ecb6b1a
import json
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
    project_dir = Path(project_dir)
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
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
        + "        references: \"ref('customer')\"\n",
        encoding="utf-8",
    )
    return project_dir


def _poll(fn, expected, timeout=5.0):
    deadline = time.monotonic() + timeout
    value = fn()
    while value != expected and time.monotonic() < deadline:
        time.sleep(0.05)
        value = fn()
    return value


def test_cs_erd_003_docs_page_explores_and_exports(tmp_path, browser):
    project_dir = _write_project(tmp_path / "project")
    pdir = str(project_dir)

    code = docs_task.main(
        ["docs", "generate", "--project-dir", pdir, "--profiles-dir", pdir]
    )
    assert code == 0

    index = project_dir / "target" / "docs" / "index.html"
    assert index.is_file()

    page = browser.open(index, width=1280, height=800)

    nodes = page.find(css="#dmt-erd .dmt-node")
    edges = page.find(css="#dmt-erd .dmt-edge")
    assert _poll(nodes.count, 2) == 2
    assert _poll(edges.count, 1) == 1
    assert page.console_errors() == []
    assert page.blocked_requests() == []

    page.find(css="#dmt-search").fill("orders")
    first = page.find(css=".dmt-result").nth(0)
    assert first.text() == "orders"
    first.click()
    assert page.find(css="#dmt-detail h2").text() == "orders"

    page.find(role="button", name="Export SVG").click()
    names = _poll(lambda: [p.name for p in page.downloads()], ["erd.svg"])
    assert names == ["erd.svg"]

    assert page.console_errors() == []
    assert page.blocked_requests() == []