# hotdocs-criterion: sha256:63e7aa6e478e9e27e966ef803383ca5ff5fc228e99bdf1507f6fb73f66989836
import os

import pytest

import deploy_task


duckdb = pytest.importorskip("duckdb")


MESSAGE_REFUSED = "Apply refused: existing rows violate constraints the plan would enforce"
MESSAGE_OFFLINE = "--preflight needs a connection; it cannot be combined with --offline"


def model_text(name_not_null):
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string\n"
        "      - name: name\n"
        "        type: string\n"
    )
    if name_not_null:
        text = text + "        nullable: false\n"
    return text


def write_project(project_dir, db_path):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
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
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "models", "customer.yml"), "w") as f:
        f.write(model_text(False))


def name_is_nullable(db_path):
    con = duckdb.connect(database=db_path)
    try:
        rows = con.execute(
            "SELECT is_nullable FROM information_schema.columns "
            "WHERE lower(table_schema) = 'main' AND lower(table_name) = 'customer' "
            "AND lower(column_name) = 'name'"
        ).fetchall()
    finally:
        con.close()
    assert len(rows) == 1, rows
    value = rows[0][0]
    if isinstance(value, bool):
        return value
    return str(value).upper() in ("YES", "TRUE")


def test_ac_dtask_022_preflight_refuses_apply_and_offline_conflict(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    db_path = str(tmp_path / "dev.duckdb")
    write_project(project_dir, db_path)

    # Apply once.
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    assert name_is_nullable(db_path)

    # Insert a row whose name is NULL.
    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id, email, name) VALUES (2, 'b@x', NULL)")
    finally:
        con.close()

    # Change name to nullable: false.
    with open(os.path.join(project_dir, "models", "customer.yml"), "w") as f:
        f.write(model_text(True))

    rc = deploy_task.main(["apply", "--project-dir", project_dir, "--preflight"])
    out = capsys.readouterr()
    assert rc == 2, out.out + out.err
    assert MESSAGE_REFUSED in out.err
    assert name_is_nullable(db_path)

    rc = deploy_task.main(["plan", "--project-dir", project_dir, "--preflight", "--offline"])
    out = capsys.readouterr()
    assert rc == 3, out.out + out.err
    assert MESSAGE_OFFLINE in out.err