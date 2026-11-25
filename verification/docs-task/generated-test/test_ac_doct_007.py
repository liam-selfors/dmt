# hotdocs-criterion: sha256:062ca009904e437a414a827d0fa4955cfff503f3b6b3cad29cf26298ed83bdac
import sys
from pathlib import Path

import docs_task


def _write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(base):
    project_dir = base / "shop"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    db_path = str(project_dir / "dev.duckdb")
    _write(
        project_dir / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    _write(
        project_dir / "models" / "shop.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "      - name: email\n"
        "        type: string\n"
        "    primary_key: [customer_id]\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "    primary_key: [order_id]\n"
        "    foreign_keys:\n"
        "      - name: fk_orders_customer\n"
        "        columns: [customer_id]\n"
        "        references: " + repr("ref('customer')").replace("\\'", "'") + "\n",
    )
    return project_dir


def test_erd_export_reuses_loaded_module_and_loads_package_from_repo_root(
    tmp_path, capsys, monkeypatch
):
    project_dir = _make_project(tmp_path / "proj")
    argv = [
        "erd",
        "export",
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
        "--format",
        "mermaid",
    ]

    rc = docs_task.main(list(argv))
    first = capsys.readouterr()
    assert rc == 0, first.out + first.err

    loaded = sys.modules.get("erd_exporters")
    assert loaded is not None

    def patched_export(graph, fmt, **kw):
        return "PATCHED\n"

    monkeypatch.setattr(loaded, "export", patched_export)

    rc = docs_task.main(list(argv))
    second = capsys.readouterr()
    assert rc == 0, second.out + second.err
    assert "PATCHED" in second.out.splitlines()

    fake_root = tmp_path / "fake_repo"
    pkg_dir = fake_root / "gen" / "erd-exporters" / "erd_exporters"
    _write(pkg_dir / "__init__.py", "from .impl import export\n")
    _write(
        pkg_dir / "impl.py",
        "def export(graph, fmt, **kw):\n"
        "    return " + repr("PKG %d\n") + " % len(graph[" + repr("nodes") + "])\n",
    )

    monkeypatch.delitem(sys.modules, "erd_exporters")
    try:
        rc = docs_task.main(list(argv), repo_root=str(fake_root))
        third = capsys.readouterr()
    finally:
        sys.modules.pop("erd_exporters.impl", None)
    assert rc == 0, third.out + third.err
    assert "PKG 2" in third.out.splitlines()