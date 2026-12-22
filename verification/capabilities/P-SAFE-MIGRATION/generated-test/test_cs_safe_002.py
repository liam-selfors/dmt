# hotdocs-criterion: sha256:ae4ed709529258eaa6eb904da22aea52a2e8788a2936fa641ad33fbe14269251
"""CS-SAFE-002: a dropped column is refused without --allow-destructive and
applied with it."""

import os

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
    "      - name: full_name\n"
    "        type: string\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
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
    "      - name: amount\n"
    "        type: \"decimal(12,2)\"\n"
)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "models").mkdir()
    db_path = str((project / "dev.duckdb").resolve())
    _write(str(project / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    _write(
        str(project / "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    _write(str(project / "models" / "shop.yml"), MODEL_WITH_EMAIL)
    return project, db_path


def _run(capfd, project, verb, *args):
    capfd.readouterr()
    code = deploy_task.main(
        [verb]
        + list(args)
        + ["--project-dir", str(project), "--profiles-dir", str(project)]
    )
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _customer_columns(duckdb, db_path):
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'main' AND table_name = 'customer'"
        ).fetchall()
    finally:
        con.close()
    return {str(r[0]).lower() for r in rows}


def test_cs_safe_002_drop_column_requires_allow_destructive(tmp_path, capfd):
    duckdb = pytest.importorskip("duckdb")
    project, db_path = _make_project(tmp_path)

    code, out = _run(capfd, project, "apply")
    assert code == 0, out
    assert "email" in _customer_columns(duckdb, db_path)

    # Delete customer.email from the model file.
    _write(str(project / "models" / "shop.yml"), MODEL_WITHOUT_EMAIL)

    code, out = _run(capfd, project, "apply")
    assert code == 2, out
    assert os.path.exists(db_path)
    assert "email" in _customer_columns(duckdb, db_path)
    lowered = out.lower()
    assert "email" in lowered, out
    assert "customer" in lowered, out
    assert "drop" in lowered, out

    code, out = _run(capfd, project, "apply", "--allow-destructive")
    assert code == 0, out
    columns = _customer_columns(duckdb, db_path)
    assert "email" not in columns
    assert "id" in columns