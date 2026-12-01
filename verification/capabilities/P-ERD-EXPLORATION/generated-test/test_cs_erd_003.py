# hotdocs-criterion: sha256:36cbb1fc546674a1c15714f51b9ad9aaa6d760deb1c41635f746ccc0d99cf911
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(project_dir):
    project_dir = Path(project_dir)
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)

    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )

    db_path = str((project_dir / "dev.duckdb").resolve())
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")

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
        + "        references: " + "\"ref('customer')\"" + "\n"
    )
    (project_dir / "models" / "shop.yml").write_text(model, encoding="utf-8")
    return project_dir


def _wait_for(predicate, timeout=5.0, interval=0.05):
    deadline = time.monotonic() + timeout
    result = predicate()
    while not result and time.monotonic() < deadline:
        time.sleep(interval)
        result = predicate()
    return result


def test_cs_erd_003_docs_site_erd_search_detail_and_export(browser, tmp_path, capsys):
    project_dir = _write_project(tmp_path / "project")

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
    captured = capsys.readouterr()
    assert code == 0, captured.out + captured.err

    index = project_dir / "target" / "docs" / "index.html"
    assert index.is_file()

    page = browser.open(index.resolve(), width=1280, height=800)

    nodes = page.find(css="#dmt-erd .dmt-node")
    edges = page.find(css="#dmt-erd .dmt-edge")
    _wait_for(lambda: nodes.count() == 2 and edges.count() == 1)
    assert nodes.count() == 2
    assert edges.count() == 1
    assert page.console_errors() == []
    assert page.blocked_requests() == []

    page.find(css="#dmt-search").fill("orders")
    first_result = page.find(css=".dmt-result").nth(0)
    assert first_result.text() == "orders"

    first_result.click()
    assert page.find(css="#dmt-detail h2").text() == "orders"

    page.find(role="button", name="Export SVG").click()
    _wait_for(lambda: len(page.downloads()) >= 1)
    downloads = page.downloads()
    assert [Path(p).name for p in downloads] == ["erd.svg"]

    assert page.console_errors() == []
    assert page.blocked_requests() == []