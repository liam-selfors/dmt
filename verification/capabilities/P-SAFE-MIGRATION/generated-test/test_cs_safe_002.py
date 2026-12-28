# hotdocs-criterion: sha256:7825cda5337d61ea517c5ab1e54624e25da69b01d49eb066f377f8d51c97095d
import json

import pytest

import deploy_task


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


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "shop.yml").write_text(MODEL_WITH_EMAIL)
    return db_path


def _run(verb_args, project_dir, capfd):
    capfd.readouterr()
    argv = list(verb_args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


def _customer_columns(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'main' AND table_name = 'customer'"
        ).fetchall()
    finally:
        con.close()
    return {r[0].lower() for r in rows}


def test_cs_safe_002_drop_column_requires_allow_destructive(tmp_path, capfd):
    pytest.importorskip("duckdb")
    project_dir = tmp_path / "shop"
    db_path = _write_project(project_dir)

    # Given that applied project
    code, output = _run(["apply"], project_dir, capfd)
    assert code == 0, output
    cols = _customer_columns(db_path)
    assert "email" in cols, cols

    # after the column customer.email is deleted from the model file
    (project_dir / "models" / "shop.yml").write_text(MODEL_WITHOUT_EMAIL)

    # When "dmt apply" runs without --allow-destructive
    code, output = _run(["apply"], project_dir, capfd)

    # Then it exits 2
    assert code == 2, output
    # the warehouse still has customer.email
    cols = _customer_columns(db_path)
    assert "email" in cols, cols
    # and the output names the destructive step
    lowered = output.lower()
    assert "email" in lowered, output
    assert "drop" in lowered, output

    # and when it runs with --allow-destructive, it exits 0 and the column is gone
    code, output = _run(["apply", "--allow-destructive"], project_dir, capfd)
    assert code == 0, output
    cols = _customer_columns(db_path)
    assert "email" not in cols, cols
    assert "id" in cols, cols