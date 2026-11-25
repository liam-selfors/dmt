# hotdocs-criterion: sha256:c458f302f41f0e43cf37ac087caa883186f7141c5ef82954bd34f9d9db9a9e21
import json
import os
from pathlib import Path

import docs_task


PROJECT_YML = "name: shop\n" + "config-version: 1\n"


def models_yml(fk_ref):
    return (
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "      - name: email\n"
        + "        type: string\n"
        + "    primary_key: [customer_id]\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "    primary_key: [order_id]\n"
        + "    foreign_keys:\n"
        + "      - name: fk_orders_customer\n"
        + "        columns: [customer_id]\n"
        + "        references: " + json.dumps(fk_ref) + "\n"
    )


def duckdb_profiles(db_path):
    return (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(str(db_path)) + "\n"
        + "      schema: main\n"
    )


def postgres_profiles():
    return (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      host: \"127.0.0.1\"\n"
        + "      port: 1\n"
        + "      user: dmt\n"
        + "      password: dmt\n"
        + "      dbname: dmt\n"
        + "      schema: public\n"
        + "      connect_retries: 0\n"
        + "      connect_timeout: 3\n"
    )


def make_project(root, profiles_text, fk_ref):
    root.mkdir(parents=True, exist_ok=True)
    (root / "dmt_project.yml").write_text(PROJECT_YML)
    (root / "models").mkdir()
    (root / "models" / "shop.yml").write_text(models_yml(fk_ref))
    (root / "profiles.yml").write_text(profiles_text)
    return root


def run(project, extra):
    argv = ["docs", "generate", "--project-dir", str(project),
            "--profiles-dir", str(project)] + extra
    return docs_task.main(argv)


def test_ac_doct_006(tmp_path, capsys):
    # First: duckdb file target with --catalog
    p1 = tmp_path / "p1"
    p1.mkdir()
    make_project(p1 / "shop", duckdb_profiles(p1 / "shop" / "dev.duckdb"), "ref('customer')")
    proj1 = p1 / "shop"
    capsys.readouterr()
    rc1 = run(proj1, ["--catalog"])
    out1 = capsys.readouterr()
    assert rc1 == 0, out1.err
    catalog_path = proj1 / "target" / "catalog.json"
    assert catalog_path.is_file()
    json.loads(catalog_path.read_text())

    # Second: postgres at 127.0.0.1 port 1, connect_retries 0
    proj2 = make_project(tmp_path / "p2" / "shop", postgres_profiles(), "ref('customer')")
    rc2 = run(proj2, ["--catalog"])
    out2 = capsys.readouterr()
    assert rc2 == 4, out2.err
    assert out2.err.strip() != ""
    docs_dir = proj2 / "target" / "docs"
    assert not (docs_dir / "index.html").exists()
    assert not docs_dir.exists() or not any(docs_dir.iterdir())

    # Third: foreign key to a missing entity, no --catalog
    proj3 = make_project(
        tmp_path / "p3" / "shop",
        duckdb_profiles(tmp_path / "p3" / "shop" / "dev.duckdb"),
        "ref('missing_entity')",
    )
    rc3 = run(proj3, [])
    out3 = capsys.readouterr()
    assert rc3 == 1, out3.err
    assert "missing_entity" in out3.err