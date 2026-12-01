# hotdocs-criterion: sha256:058474121d3ccd13e2806adf32cd3c51de5773d34b31408e73cac5a3b958e80f
"""CS-SAFE-002: a destructive change is refused without --allow-destructive
and applied with it."""

import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


CUSTOMER_WITH_EMAIL = (
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "      - name: full_name\n"
    "        type: string\n"
)

CUSTOMER_WITHOUT_EMAIL = (
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: full_name\n"
    "        type: string\n"
)

ORDERS = (
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
    "      - name: amount\n"
    "        type: \"decimal(12,2)\"\n"
)


def write_model(project_dir, customer_block):
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    text = "version: 1\n" + "entities:\n" + customer_block + ORDERS
    with open(os.path.join(models, "shop.yml"), "w", encoding="utf-8") as fh:
        fh.write(text)


def make_project(project_dir):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w", encoding="utf-8") as fh:
        fh.write("name: shop\n" + "config-version: 1\n")
    db_path = os.path.join(project_dir, "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w", encoding="utf-8") as fh:
        fh.write(profiles)
    write_model(project_dir, CUSTOMER_WITH_EMAIL)
    return db_path


def run(verb_args, project_dir):
    argv = list(verb_args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    return deploy_task.main(argv)


def customer_columns(duckdb, db_path):
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE lower(table_name) = 'customer' AND lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    return {str(r[0]).lower() for r in rows}


def test_cs_safe_002_destructive_drop_requires_allow_destructive(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path)
    db_path = make_project(project_dir)

    # Given: the applied project
    code = run(["apply"], project_dir)
    out = capsys.readouterr()
    assert code == 0, out.out + out.err
    cols = customer_columns(duckdb, db_path)
    assert "email" in cols, cols

    # after customer.email is deleted from the model file
    write_model(project_dir, CUSTOMER_WITHOUT_EMAIL)

    # When: apply runs without --allow-destructive
    code = run(["apply"], project_dir)
    out = capsys.readouterr()
    output = out.out + out.err
    # Then: refused by policy
    assert code == 2, output
    cols = customer_columns(duckdb, db_path)
    assert "email" in cols, cols
    # the output names the destructive step
    lowered = output.lower()
    assert "email" in lowered, output
    assert "drop" in lowered, output

    # And: with --allow-destructive it exits 0 and the column is gone
    code = run(["apply", "--allow-destructive"], project_dir)
    out = capsys.readouterr()
    assert code == 0, out.out + out.err
    cols = customer_columns(duckdb, db_path)
    assert "email" not in cols, cols
    assert "id" in cols, cols
    assert "full_name" in cols, cols