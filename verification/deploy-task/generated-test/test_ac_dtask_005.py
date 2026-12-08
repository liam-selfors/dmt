# hotdocs-criterion: sha256:ca29a8a1371c97427d69e5309b19ebb1df56ad79b71200b756b8fa10b5b37fc3
"""AC-DTASK-005: a destructive plan is refused without --allow-destructive
(exit 2, stderr names the step, nothing applied) and applied with it
(exit 0, the column is gone)."""

import os

import pytest

import deploy_task


duckdb = pytest.importorskip("duckdb")


MODEL_WITH_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(255)\n"
)

MODEL_WITHOUT_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    db_path = tmp_path / "dev.duckdb"
    _write(
        project / "dmt_project.yml",
        "name: shop\n" + "config-version: 1\n" + "profile: shop\n",
    )
    _write(
        project / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(db_path)) + "\n"
        "      schema: main\n",
    )
    _write(project / "models" / "customer.yml", MODEL_WITH_EMAIL)
    return project, db_path


def _customer_columns(db_path):
    con = duckdb.connect(str(db_path))
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE lower(table_name) = 'customer' AND lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    return {str(r[0]).lower() for r in rows}


def test_ac_dtask_005_destructive_refused_then_allowed(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project, db_path = _make_project(tmp_path)
    proj = str(project)

    # Given: the project has been applied.
    rc0 = deploy_task.main(["apply", "--project-dir", proj])
    first_out = capsys.readouterr()
    assert rc0 == 0, first_out.out + first_out.err
    assert "email" in _customer_columns(db_path)

    # ... and customer.email is then deleted from its model file.
    _write(project / "models" / "customer.yml", MODEL_WITHOUT_EMAIL)

    # When: apply without --allow-destructive.
    rc1 = deploy_task.main(["apply", "--project-dir", proj])
    refused = capsys.readouterr()

    # Then: refused with 2, stderr names the destructive step, column kept.
    assert rc1 == 2, refused.out + refused.err
    assert "email" in refused.err.lower(), refused.err
    assert "email" in _customer_columns(db_path)

    # When: apply with --allow-destructive.
    rc2 = deploy_task.main(["apply", "--project-dir", proj, "--allow-destructive"])
    allowed = capsys.readouterr()

    # Then: returns 0 and the column is gone.
    assert rc2 == 0, allowed.out + allowed.err
    cols = _customer_columns(db_path)
    assert "customer_id" in cols
    assert "email" not in cols