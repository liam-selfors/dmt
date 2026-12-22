# hotdocs-criterion: sha256:80356c14bf01c23947c31c0c5cdbff45962f44eb7d506528fdcb108d3f9b8da2
"""CS-ERD-003: the generated docs page shows an interactive ERD that can be
searched, focused and exported to SVG, offline in a browser."""

import time
from pathlib import Path

import docs_task


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "models").mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n",
        encoding="utf-8",
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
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


def _wait_for(predicate, timeout=5.0, interval=0.1):
    deadline = time.monotonic() + timeout
    while True:
        result = predicate()
        if result or time.monotonic() >= deadline:
            return result
        time.sleep(interval)


def test_cs_erd_003_interactive_erd_in_browser(tmp_path, browser, capsys):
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
    captured = capsys.readouterr()
    assert code == 0, captured.out + captured.err

    index = project_dir / "target" / "docs" / "index.html"
    assert index.is_file()

    page = browser.open(index, width=1280, height=800)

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
    _wait_for(lambda: any(Path(p).name == "erd.svg" for p in page.downloads()))
    names = [Path(p).name for p in page.downloads()]
    assert "erd.svg" in names

    assert page.console_errors() == []
    assert page.blocked_requests() == []