# hotdocs-criterion: sha256:c458f302f41f0e43cf37ac087caa883186f7141c5ef82954bd34f9d9db9a9e21
import os
from pathlib import Path

import docs_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_project(root, *, target="duckdb", fk_ref="customer"):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    _write(root / "dmt_project.yml", "name: shop\nconfig-version: 1\n")

    if target == "duckdb":
        db_path = (root / "dev.duckdb").as_posix()
        output = (
            "      type: duckdb\n"
            + "      path: " + repr(db_path) + "\n"
            + "      schema: main\n"
        )
    else:
        output = (
            "      type: postgres\n"
            + "      host: " + repr("127.0.0.1") + "\n"
            + "      port: 1\n"
            + "      user: " + repr("dmt") + "\n"
            + "      password: " + repr("dmt") + "\n"
            + "      dbname: " + repr("shop") + "\n"
            + "      schema: public\n"
            + "      connect_timeout: 2\n"
            + "      connect_retries: 0\n"
        )
    _write(
        root / "profiles.yml",
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + output,
    )

    model = (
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
        + "        references: \"ref('" + fk_ref + "')\"\n"
    )
    _write(root / "models" / "shop.yml", model)
    return str(root)


def _run(argv):
    return docs_task.main(argv)


def test_ac_doct_006_catalog_connection_error_and_compile_failure(tmp_path, capsys):
    # 1) duckdb target with --catalog: returns 0 and writes target/catalog.json
    proj1 = _build_project(tmp_path / "shop_duckdb", target="duckdb")
    capsys.readouterr()
    rc1 = _run(["docs", "generate", "--project-dir", proj1,
                "--profiles-dir", proj1, "--catalog"])
    out1 = capsys.readouterr()
    assert rc1 == 0, out1.err
    assert (Path(proj1) / "target" / "catalog.json").is_file()

    # 2) postgres at 127.0.0.1:1 with --catalog: returns 4, stderr non-empty, no docs
    proj2 = _build_project(tmp_path / "shop_pg", target="postgres")
    capsys.readouterr()
    rc2 = _run(["docs", "generate", "--project-dir", proj2,
                "--profiles-dir", proj2, "--catalog"])
    out2 = capsys.readouterr()
    assert rc2 == 4, out2.err
    assert out2.err.strip() != ""
    docs_dir = Path(proj2) / "target" / "docs"
    assert not (docs_dir / "index.html").exists()
    assert not docs_dir.exists() or not any(docs_dir.iterdir())

    # 3) foreign key to ref('missing_entity'), no --catalog: returns 1, stderr names it
    proj3 = _build_project(tmp_path / "shop_missing", target="duckdb",
                           fk_ref="missing_entity")
    capsys.readouterr()
    rc3 = _run(["docs", "generate", "--project-dir", proj3,
                "--profiles-dir", proj3])
    out3 = capsys.readouterr()
    assert rc3 == 1, out3.err
    assert "missing_entity" in out3.err