# hotdocs-criterion: sha256:42fa796e720573032e484ded129380371ba21bf0fc42f9b2382b60131096bcc0
import sys
from pathlib import Path

import docs_task


def _write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(project_dir):
    project_dir = Path(project_dir)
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
        "        references: " + repr("ref('customer')") + "\n",
    )
    return project_dir


def _write_fake_package(repo_root):
    pkg = Path(repo_root) / "gen" / "erd-exporters" / "erd_exporters"
    _write(pkg / "__init__.py", "from .impl import export\n")
    impl_src = "\n".join([
        "def export(graph, fmt, **kw):",
        "    return " + repr("PKG ") + " + str(len(graph[" + repr("nodes") + "])) + " + repr("\n"),
        "",
    ])
    _write(pkg / "impl.py", impl_src)


def test_ac_doct_007_erd_exporters_shared_and_package_loaded(tmp_path, capsys, monkeypatch):
    project_dir = _make_project(tmp_path / "shop")
    argv = [
        "erd", "export",
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
        "--format", "mermaid",
    ]

    # Already run once.
    rc0 = docs_task.main(list(argv))
    capsys.readouterr()
    assert rc0 == 0

    assert "erd_exporters" in sys.modules
    loaded = sys.modules["erd_exporters"]

    def patched_export(graph, fmt, **kw):
        return "PATCHED\n"

    monkeypatch.setattr(loaded, "export", patched_export)

    rc1 = docs_task.main(list(argv))
    out1 = capsys.readouterr().out
    assert rc1 == 0
    assert "PATCHED" in [line.strip() for line in out1.splitlines()], out1

    # Second scenario: erd_exporters removed from sys.modules, package-shaped fake under repo_root.
    repo_root = tmp_path / "repo"
    _write_fake_package(repo_root)

    before_sub = {k for k in sys.modules if k.startswith("erd_exporters.")}
    monkeypatch.delitem(sys.modules, "erd_exporters")
    try:
        rc2 = docs_task.main(list(argv), repo_root=str(repo_root))
        out2 = capsys.readouterr().out
    finally:
        for k in [k for k in sys.modules if k.startswith("erd_exporters.")]:
            if k not in before_sub:
                del sys.modules[k]

    assert rc2 == 0
    assert "PKG 2" in [line.strip() for line in out2.splitlines()], out2