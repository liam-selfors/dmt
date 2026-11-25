# hotdocs-criterion: sha256:827312de83de83b14c4d2eb16ab1a30f69df9b1311ff86c2c0f02bcb096ae01f
import os
import re

import docs_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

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
    project.mkdir()
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YML)
    db_path = str(project / "dev.duckdb")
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
    return str(project)


def _run(capsys, project_dir, extra):
    argv = [
        "erd", "export",
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
        "--format", "mermaid",
    ] + extra
    capsys.readouterr()
    rc = docs_task.main(argv)
    out = capsys.readouterr().out
    assert rc == 0, out
    return out


def _column_names(out):
    names = []
    for line in out.splitlines():
        s = line.strip()
        if not s or s == "erDiagram" or s.endswith("{") or s == "}":
            continue
        if '"' in s or ":" in s or "--" in s:
            continue
        tokens = s.split()
        if len(tokens) >= 2:
            names.append(tokens[1])
    return names


def _has_block(out, name):
    return re.search(r"(?m)^\s*" + re.escape(name) + r"\s*\{", out) is not None


def _has_relationship(out):
    for line in out.splitlines():
        if "fk_orders_customer" in line and "--" in line:
            return True
    return False


def test_erd_export_column_modes(tmp_path, capsys, monkeypatch):
    project_dir = _make_project(tmp_path)
    monkeypatch.chdir(project_dir)

    out_all = _run(capsys, project_dir, [])
    cols_all = _column_names(out_all)
    assert "customer_id" in cols_all
    assert "email" in cols_all
    assert "order_id" in cols_all

    out_keys = _run(capsys, project_dir, ["--column-mode", "keys"])
    cols_keys = _column_names(out_keys)
    assert "customer_id" in cols_keys
    assert "order_id" in cols_keys
    assert "email" not in cols_keys

    out_none = _run(capsys, project_dir, ["--column-mode", "none"])
    assert _has_block(out_none, "customer")
    assert _has_block(out_none, "orders")
    assert _column_names(out_none) == []
    assert _has_relationship(out_none)
    assert os.path.isdir(project_dir)