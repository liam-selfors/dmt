# hotdocs-criterion: sha256:c9367079c804605436d3309143c7edbd2b8cd004b8a65ee7da1484b6741c8678
import os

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
    proj = tmp_path / "shop"
    proj.mkdir()
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(proj / "dev.duckdb")
    (proj / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    models = proj / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YML)
    return proj


def _column_names(text):
    names = []
    for line in text.splitlines():
        if line.startswith("    ") and line.strip() and not line.strip().startswith("}"):
            tokens = line.split()
            if len(tokens) >= 2:
                names.append(tokens[1])
    return names


def _run(capsys, argv):
    capsys.readouterr()
    rc = docs_task.main(argv)
    out = capsys.readouterr().out
    assert rc == 0, out
    return out


def test_ac_doct_005_erd_export_column_modes(tmp_path, monkeypatch, capsys):
    proj = _make_project(tmp_path)
    monkeypatch.setenv("DMT_PROFILES_DIR", str(proj))
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    d = str(proj)
    base = ["erd", "export", "--project-dir", d, "--format", "mermaid"]

    out_all = _run(capsys, list(base))
    out_keys = _run(capsys, base + ["--column-mode", "keys"])
    out_none = _run(capsys, base + ["--column-mode", "none"])

    cols_all = _column_names(out_all)
    assert "customer_id" in cols_all
    assert "email" in cols_all
    assert "order_id" in cols_all

    cols_keys = _column_names(out_keys)
    assert "customer_id" in cols_keys
    assert "order_id" in cols_keys
    assert "email" not in cols_keys

    lines_none = out_none.splitlines()
    stripped = [ln.strip() for ln in lines_none]
    assert "customer {" in stripped
    assert "orders {" in stripped
    assert _column_names(out_none) == []
    rel = [
        ln for ln in lines_none
        if "fk_orders_customer" in ln and "--" in ln
    ]
    assert len(rel) == 1
    assert "customer" in rel[0]
    assert "orders" in rel[0]