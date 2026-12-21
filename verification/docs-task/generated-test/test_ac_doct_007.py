# hotdocs-criterion: sha256:1c284e5ba40de478ff5412d4772aa7985223376ad0cf9fd7ce4aa425c78b3ace
import sys
from pathlib import Path

import docs_task


def _write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(root):
    proj = Path(root) / "shop"
    proj.mkdir(parents=True, exist_ok=True)
    _write(proj / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    db_path = str(proj / "dev.duckdb")
    _write(
        proj / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    _write(
        proj / "models" / "shop.yml",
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
        "        references: \"ref('customer')\"\n",
    )
    return str(proj)


def test_ac_doct_007_erd_exporters_shared_and_package_loaded(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = _make_project(tmp_path / "work")
    argv = ["erd", "export", "--project-dir", project_dir, "--format", "mermaid"]

    # Initial run: loads the real erd_exporters into sys.modules.
    rc = docs_task.main(list(argv))
    assert rc == 0
    capsys.readouterr()
    assert "erd_exporters" in sys.modules

    # First: patch the already-loaded module's export; it must be reused.
    loaded = sys.modules["erd_exporters"]

    def patched_export(graph, fmt, *, column_mode="all", layout=None, repo_root=None):
        return "PATCHED\n"

    monkeypatch.setattr(loaded, "export", patched_export)
    rc = docs_task.main(list(argv))
    out = capsys.readouterr().out
    assert rc == 0
    assert "PATCHED" in out.splitlines()

    # Second: remove from sys.modules and supply a package-shaped dependency.
    monkeypatch.delitem(sys.modules, "erd_exporters")
    had_impl = "erd_exporters.impl" in sys.modules
    old_impl = sys.modules.get("erd_exporters.impl")
    if had_impl:
        del sys.modules["erd_exporters.impl"]

    repo_root = tmp_path / "repo"
    pkg = repo_root / "gen" / "erd-exporters" / "erd_exporters"
    _write(pkg / "__init__.py", "from .impl import export\n")
    _write(
        pkg / "impl.py",
        "def export(graph, fmt, **kw):\n"
        "    return " + repr("PKG %d\n") + " % len(graph[" + repr("nodes") + "])\n",
    )

    try:
        rc = docs_task.main(list(argv), repo_root=str(repo_root))
        out = capsys.readouterr().out
    finally:
        sys.modules.pop("erd_exporters.impl", None)
        if had_impl:
            sys.modules["erd_exporters.impl"] = old_impl
    assert rc == 0
    assert "PKG 2" in out.splitlines()