# hotdocs-criterion: sha256:24952ebdd655f1403e6b9ccb259b51483dcb9424ee0cbbf00f02b9369e7d9f5b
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
    "      - name: full_name\n"
    "        type: string\n"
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

MODEL_WITHOUT_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: full_name\n"
    "        type: string\n"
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


def write_project(project_dir):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    db_path = os.path.join(project_dir, "dev.duckdb")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(db_path) + "\n"
            "      schema: main\n"
        )
    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as f:
        f.write(MODEL_WITH_EMAIL)
    return db_path


def run(verb, project_dir, *args):
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    return deploy_task.main(argv)


def customer_columns(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE lower(table_name) = 'customer' AND lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    return {str(r[0]).lower() for r in rows}


def test_cs_safe_002_destructive_drop_refused_then_allowed(tmp_path, capfd):
    project_dir = str(tmp_path.resolve())
    db_path = write_project(project_dir)

    # Given: the applied project (CS-SAFE-001)
    rc = run("apply", project_dir)
    capfd.readouterr()
    assert rc == 0
    cols = customer_columns(db_path)
    assert "email" in cols

    # ... after customer.email is deleted from the model file
    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as f:
        f.write(MODEL_WITHOUT_EMAIL)

    # When: dmt apply without --allow-destructive
    rc = run("apply", project_dir)
    captured = capfd.readouterr()
    output = captured.out + captured.err

    # Then: exits 2, warehouse still has the column, output names the step
    assert rc == 2, output
    assert "email" in customer_columns(db_path)
    lowered = output.lower()
    assert "email" in lowered, output
    assert "drop" in lowered, output
    assert "customer" in lowered, output

    # And: with --allow-destructive it exits 0 and the column is gone
    rc = run("apply", project_dir, "--allow-destructive")
    captured = capfd.readouterr()
    output = captured.out + captured.err
    assert rc == 0, output
    cols = customer_columns(db_path)
    assert "email" not in cols
    assert "id" in cols
    assert "full_name" in cols