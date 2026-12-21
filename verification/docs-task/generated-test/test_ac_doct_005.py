# hotdocs-criterion: sha256:ce997cf9ae6dbb366978707fb1247313801c3b6f69193816d9ea03a217ef6ca8
"""AC-DOCT-005: `dmt erd export --format mermaid` honours --column-mode all|keys|none."""

import docs_task


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir(parents=True, exist_ok=True)
    (models / "shop.yml").write_text(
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
        + "        references: " + repr("ref('customer')").replace("\\'", "''") + "\n",
        encoding="utf-8",
    )


def _references_line():
    return "ref('customer')"


def _column_names(text):
    """Column lines in Mermaid output: '    <type> <col>[ PK][ FK][ UK]'."""
    names = []
    for line in text.splitlines():
        if not line.startswith("    "):
            continue
        stripped = line.strip()
        if not stripped or stripped == "}" or "--" in stripped or stripped.endswith("{"):
            continue
        tokens = stripped.split()
        if len(tokens) >= 2:
            names.append(tokens[1])
    return names


def _stripped_lines(text):
    return [line.strip() for line in text.splitlines()]


def _run(capsys, project_dir, extra):
    capsys.readouterr()
    argv = ["erd", "export", "--project-dir", str(project_dir), "--format", "mermaid"] + extra
    rc = docs_task.main(argv)
    out = capsys.readouterr().out
    assert rc == 0, out
    return out


def test_ac_doct_005_column_modes(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = tmp_path / "shop"
    _write_project(project_dir)
    monkeypatch.chdir(project_dir)

    first = _run(capsys, project_dir, [])
    second = _run(capsys, project_dir, ["--column-mode", "keys"])
    third = _run(capsys, project_dir, ["--column-mode", "none"])

    # All columns (default)
    assert "erDiagram" in first
    cols1 = _column_names(first)
    assert "customer_id" in cols1
    assert "email" in cols1
    assert "order_id" in cols1

    # Keys only
    cols2 = _column_names(second)
    assert "customer_id" in cols2
    assert "order_id" in cols2
    assert "email" not in cols2

    # No columns
    lines3 = _stripped_lines(third)
    assert "customer {" in lines3
    assert "orders {" in lines3
    assert _column_names(third) == []
    rel = [
        line for line in lines3
        if "fk_orders_customer" in line and "--" in line
    ]
    assert rel, third
    assert any(
        line.startswith("customer ") and " orders " in line for line in rel
    ), third