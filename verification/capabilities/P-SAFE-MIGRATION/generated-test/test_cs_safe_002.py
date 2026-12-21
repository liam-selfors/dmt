# hotdocs-criterion: sha256:2b812fecd0b71c4083adb8f3da3192d60515ffcfad1ac8556f5a7666700de173
import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_WITH_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
)

MODEL_WITHOUT_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
)


def write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_project(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "models").mkdir()
    write(str(project / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    db_path = os.path.abspath(str(project / "dev.duckdb"))
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    write(str(project / "profiles.yml"), profiles)
    write(str(project / "models" / "shop.yml"), MODEL_WITH_EMAIL)
    return project, db_path


def run(verb, project, *args):
    argv = [verb] + list(args) + [
        "--project-dir", str(project),
        "--profiles-dir", str(project),
    ]
    return deploy_task.main(argv)


def customer_columns(duckdb, db_path):
    con = duckdb.connect(db_path)
    try:
        rows = con.execute(
            "SELECT lower(column_name) FROM information_schema.columns "
            "WHERE lower(table_name) = 'customer' AND lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    return {r[0] for r in rows}


def test_cs_safe_002_destructive_drop_column_requires_allow_destructive(tmp_path, capfd):
    duckdb = pytest.importorskip("duckdb")
    project, db_path = make_project(tmp_path)

    code = run("apply", project)
    out = capfd.readouterr()
    assert code == 0, out.out + out.err
    cols = customer_columns(duckdb, db_path)
    assert "email" in cols
    assert "id" in cols

    # Delete customer.email from the model file
    write(str(project / "models" / "shop.yml"), MODEL_WITHOUT_EMAIL)

    code = run("apply", project)
    out = capfd.readouterr()
    text = out.out + out.err
    assert code == 2, text
    assert "email" in customer_columns(duckdb, db_path)
    assert "email" in text, text
    assert "customer" in text, text

    code = run("apply", project, "--allow-destructive")
    out = capfd.readouterr()
    text = out.out + out.err
    assert code == 0, text
    cols = customer_columns(duckdb, db_path)
    assert "email" not in cols
    assert "id" in cols