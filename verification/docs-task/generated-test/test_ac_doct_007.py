# hotdocs-criterion: sha256:6682192a4cfd8dc6f01aca90d73ba50106f9b95ca426a848214e3db7c6c2a76e
import sys

import docs_task


MODEL_YML = (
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
    "        references: \"ref('customer')\"\n"
)


def _make_project(tmp_path):
    project = tmp_path / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "models" / "shop.yml").write_text(MODEL_YML)
    db_path = str(tmp_path / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles)
    return project


def _make_fake_repo(tmp_path):
    repo_root = tmp_path / "fake_repo"
    pkg = repo_root / "gen" / "erd-exporters" / "erd_exporters"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("from .impl import export\n")
    (pkg / "impl.py").write_text(
        "def export(graph, fmt, **kw):\n"
        "    return 'PKG ' + str(len(graph['nodes'])) + '\\n'\n"
    )
    return repo_root


def test_erd_export_uses_shared_loaded_module_then_repo_root_package(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _make_project(tmp_path)
    monkeypatch.chdir(tmp_path)
    argv = ["erd", "export", "--project-dir", str(project), "--format", "mermaid"]

    # Initial run, loading erd_exporters for real.
    rc = docs_task.main(list(argv))
    capsys.readouterr()
    assert rc == 0

    assert "erd_exporters" in sys.modules
    loaded = sys.modules["erd_exporters"]

    def patched_export(graph, fmt, **kw):
        return "PATCHED\n"

    monkeypatch.setattr(loaded, "export", patched_export)

    rc = docs_task.main(list(argv))
    out1 = capsys.readouterr().out
    assert rc == 0
    assert "PATCHED" in out1

    # Remove the loaded module and point repo_root at a package-shaped copy.
    monkeypatch.delitem(sys.modules, "erd_exporters")
    repo_root = _make_fake_repo(tmp_path)

    rc = docs_task.main(list(argv), repo_root=str(repo_root))
    out2 = capsys.readouterr().out
    assert rc == 0
    assert "PKG 2" in out2