# hotdocs-criterion: sha256:f26939fc969c21daf2628d0f022c63395d14365b8a717b26deea22064768a00b
"""AC-DTASK-022: `dmt apply --preflight` refuses when existing rows violate a
constraint the plan would enforce, and `--preflight` cannot be combined with
`--offline` on `dmt plan`."""

import os

import pytest

import deploy_task


duckdb = pytest.importorskip("duckdb")


PREFLIGHT_REFUSAL = "Apply refused: existing rows violate constraints the plan would enforce"
OFFLINE_CONFLICT = "--preflight needs a connection; it cannot be combined with --offline"


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _model_text(name_not_null):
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


def _build_project(root):
    project_dir = os.path.join(str(root), "shop")
    db_path = os.path.join(str(root), "shop.duckdb")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    _write(os.path.join(project_dir, "models", "customer.yml"), _model_text(False))
    return project_dir, db_path


def _name_is_nullable(db_path):
    con = duckdb.connect(database=db_path, read_only=True)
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
    return str(value).upper() == "YES"


def test_apply_preflight_refuses_on_violating_rows_and_plan_rejects_offline(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir, db_path = _build_project(tmp_path)

    # Given: the project applied once.
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    first = capsys.readouterr()
    assert rc == 0, first.out + first.err

    # Then row (2, 'b@x', NULL) inserted into main.customer.
    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id, email, name) VALUES (2, 'b@x', NULL)")
    finally:
        con.close()
    assert _name_is_nullable(db_path) is True

    # Then name changed to nullable: false.
    _write(os.path.join(project_dir, "models", "customer.yml"), _model_text(True))

    # When: apply --preflight.
    rc = deploy_task.main(["apply", "--project-dir", project_dir, "--preflight"])
    captured = capsys.readouterr()

    assert rc == 2, captured.out + captured.err
    assert PREFLIGHT_REFUSAL in captured.err
    assert _name_is_nullable(db_path) is True

    # And: plan --preflight --offline is a usage error.
    rc = deploy_task.main(
        ["plan", "--project-dir", project_dir, "--preflight", "--offline"]
    )
    captured = capsys.readouterr()
    assert rc == 3, captured.out + captured.err
    assert OFFLINE_CONFLICT in captured.err