# hotdocs-criterion: sha256:2cddaa0d2515cf216bb0fed7028eddaf94ff6678fc05528228668c79caab5ee8
"""AC-DOCT-006: `dmt docs generate` exit codes for success with --catalog,
a warehouse connection error, and a compile error."""

import json
from pathlib import Path

import pytest

import docs_task


def _write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _model_text(fk_ref):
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
        "        references: " + repr(fk_ref) + "\n"
    )


def _duckdb_profile(project_dir):
    db_path = (Path(project_dir) / "dev.duckdb").resolve().as_posix()
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )


def _postgres_profile():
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
        "      dbname: " + repr("dmt") + "\n"
        "      schema: public\n"
        "      connect_retries: 0\n"
        "      connect_timeout: 2\n"
    )


def _make_project(project_dir, *, profile_text, fk_ref):
    project_dir = Path(project_dir)
    project_dir.mkdir(parents=True, exist_ok=True)
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(project_dir / "profiles.yml", profile_text)
    _write(project_dir / "models" / "shop.yml", _model_text(fk_ref))
    return project_dir


def _run(project_dir, extra):
    argv = [
        "docs",
        "generate",
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ] + list(extra)
    return docs_task.main(argv)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)


def test_docs_generate_exit_codes(tmp_path, capfd):
    pytest.importorskip("duckdb")

    # 1) duckdb file target with --catalog: success, catalog.json written.
    first = tmp_path / "shop"
    _make_project(first, profile_text=_duckdb_profile(first), fk_ref="ref('customer')")
    capfd.readouterr()
    rc1 = _run(first, ["--catalog"])
    out1 = capfd.readouterr()
    assert rc1 == 0, "stdout:\n" + out1.out + "\nstderr:\n" + out1.err
    catalog_path = first / "target" / "catalog.json"
    assert catalog_path.is_file()
    json.loads(catalog_path.read_text(encoding="utf-8"))

    # 2) copy whose target is an unreachable postgres: connection error.
    second = tmp_path / "shop_pg"
    _make_project(second, profile_text=_postgres_profile(), fk_ref="ref('customer')")
    capfd.readouterr()
    rc2 = _run(second, ["--catalog"])
    out2 = capfd.readouterr()
    assert rc2 == 4, "stdout:\n" + out2.out + "\nstderr:\n" + out2.err
    assert out2.err.strip() != ""
    docs_dir = second / "target" / "docs"
    assert not (docs_dir / "index.html").exists()
    assert not docs_dir.exists() or not any(docs_dir.iterdir())

    # 3) copy whose foreign key references a missing entity, without --catalog.
    third = tmp_path / "shop_missing"
    _make_project(third, profile_text=_duckdb_profile(third), fk_ref="ref('missing_entity')")
    capfd.readouterr()
    rc3 = _run(third, [])
    out3 = capfd.readouterr()
    assert rc3 == 1, "stdout:\n" + out3.out + "\nstderr:\n" + out3.err
    assert "missing_entity" in out3.err