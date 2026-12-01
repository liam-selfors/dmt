# hotdocs-criterion: sha256:90bd377dc96a9cb1344d6fd0e477736739487d6d8af8a214031bae01c7ac4853
import os
import shutil

import docs_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"


def model_yml(ref_target):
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
        "        references: " + repr(ref_target) + "\n"
    )


def duckdb_profiles(db_path):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(db_path)) + "\n"
        "      schema: main\n"
    )


def postgres_profiles():
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      host: " + repr("127.0.0.1") + "\n"
        "      port: " + repr(1) + "\n"
        "      user: " + repr("dmt") + "\n"
        "      password: " + repr("dmt") + "\n"
        "      dbname: " + repr("dmt") + "\n"
        "      schema: " + repr("public") + "\n"
        "      connect_retries: " + repr(0) + "\n"
        "      connect_timeout: " + repr(3) + "\n"
    )


def write_project(root, profiles_text, ref_target):
    root.mkdir(parents=True, exist_ok=True)
    (root / "dmt_project.yml").write_text(PROJECT_YML)
    (root / "models").mkdir(exist_ok=True)
    (root / "models" / "shop.yml").write_text(model_yml(ref_target))
    (root / "profiles.yml").write_text(profiles_text)


def run(project_dir, extra):
    argv = [
        "docs", "generate",
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ] + extra
    return docs_task.main(argv)


def test_ac_doct_006(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    base = tmp_path / "shop"
    write_project(base, duckdb_profiles(tmp_path / "dev.duckdb"), "ref('customer')")

    # Copies are taken before the first run, so no artifacts leak into them.
    pg = tmp_path / "shop_pg"
    shutil.copytree(base, pg)
    (pg / "profiles.yml").write_text(postgres_profiles())

    missing = tmp_path / "shop_missing"
    shutil.copytree(base, missing)
    (missing / "models" / "shop.yml").write_text(model_yml("ref('missing_entity')"))

    # First: duckdb target with --catalog.
    rc1 = run(base, ["--catalog"])
    out1 = capsys.readouterr()
    assert rc1 == 0, out1.err
    assert (base / "target" / "catalog.json").is_file()

    # Second: unreachable postgres target with --catalog.
    rc2 = run(pg, ["--catalog"])
    out2 = capsys.readouterr()
    assert rc2 == 4, out2.err
    assert out2.err.strip() != ""
    docs_dir = pg / "target" / "docs"
    assert not (docs_dir / "index.html").exists()
    assert not docs_dir.exists() or not any(os.scandir(docs_dir))

    # Third: unresolved reference, without --catalog.
    rc3 = run(missing, [])
    out3 = capsys.readouterr()
    assert rc3 == 1, out3.err
    assert "missing_entity" in out3.err