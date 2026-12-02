# hotdocs-criterion: sha256:aa50aa20debfc1da3c14bbffcc63bc019419db88f1fa6eea538dd480c232d257
"""AC-DOCT-006: dmt docs generate compiles, writes the catalog with --catalog,
returns 4 on a warehouse connection error and 1 on a compile error."""

import os
from pathlib import Path

import pytest

import docs_task


def _project_yml(name):
    return "name: " + name + "\n" + "config-version: 1\n"


def _duckdb_profiles(db_path):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(db_path)) + "\n"
        "      schema: main\n"
    )


def _postgres_profiles():
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      host: " + repr("127.0.0.1") + "\n"
        "      port: 1\n"
        "      user: " + repr("dmt") + "\n"
        "      password: " + repr("dmt") + "\n"
        "      dbname: " + repr("shop") + "\n"
        "      schema: public\n"
        "      connect_retries: 0\n"
        "      connect_timeout: 5\n"
    )


def _model_yml(referenced):
    ref_text = "ref(" + repr(referenced) + ")"
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "      - name: email\n"
        "        type: string\n"
        "    primary_key:\n"
        "      columns: [customer_id]\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "    primary_key:\n"
        "      columns: [order_id]\n"
        "    foreign_keys:\n"
        "      - name: fk_orders_customer\n"
        "        columns: [customer_id]\n"
        "        references: \"" + ref_text + "\"\n"
    )


def _make_project(root, profiles_text, referenced="customer"):
    root.mkdir(parents=True)
    (root / "dmt_project.yml").write_text(_project_yml("shop"))
    (root / "profiles.yml").write_text(profiles_text)
    models = root / "models"
    models.mkdir()
    (models / "shop.yml").write_text(_model_yml(referenced))
    return root


def _no_docs(project):
    docs = project / "target" / "docs"
    if not docs.exists():
        return True
    return not (docs / "index.html").exists() and not any(docs.rglob("*"))


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)


def test_ac_doct_006_catalog_connection_error_and_compile_error(tmp_path, capsys):
    pytest.importorskip("duckdb")

    # 1. duckdb file target with --catalog: returns 0 and writes target/catalog.json
    p1 = _make_project(
        tmp_path / "p1", _duckdb_profiles(tmp_path / "p1" / "dev.duckdb")
    )
    capsys.readouterr()
    rc1 = docs_task.main(
        [
            "docs", "generate",
            "--project-dir", str(p1),
            "--profiles-dir", str(p1),
            "--catalog",
        ]
    )
    out1 = capsys.readouterr()
    assert rc1 == 0, "stdout:\n" + out1.out + "\nstderr:\n" + out1.err
    assert (p1 / "target" / "catalog.json").is_file()

    # 2. copy whose target is postgres at 127.0.0.1 port 1: returns 4, stderr, no docs
    p2 = _make_project(tmp_path / "p2", _postgres_profiles())
    capsys.readouterr()
    rc2 = docs_task.main(
        [
            "docs", "generate",
            "--project-dir", str(p2),
            "--profiles-dir", str(p2),
            "--catalog",
        ]
    )
    out2 = capsys.readouterr()
    assert rc2 == 4, "stdout:\n" + out2.out + "\nstderr:\n" + out2.err
    assert out2.err.strip() != ""
    assert _no_docs(p2)

    # 3. copy whose foreign key references ref('missing_entity'), no --catalog: returns 1
    p3 = _make_project(
        tmp_path / "p3",
        _duckdb_profiles(tmp_path / "p3" / "dev.duckdb"),
        referenced="missing_entity",
    )
    capsys.readouterr()
    rc3 = docs_task.main(
        [
            "docs", "generate",
            "--project-dir", str(p3),
            "--profiles-dir", str(p3),
        ]
    )
    out3 = capsys.readouterr()
    assert rc3 == 1, "stdout:\n" + out3.out + "\nstderr:\n" + out3.err
    assert "missing_entity" in out3.err