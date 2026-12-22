# hotdocs-criterion: sha256:1cad21c37906fc5703a5a1b9b7698ee6210c0af765fb2a9953bfd436de489b93
"""AC-DTASK-028 (R-DTASK-015): a plan that adds a required column to a renamed
table that already has rows is refused; with a default, apply succeeds."""

import os

import pytest

import deploy_task


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_project(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    db_path = str(tmp_path / "dev.duckdb")
    write(
        str(project / "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n" + "profile: shop\n",
    )
    write(
        str(project / "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      schema: main\n"
        + "      path: " + repr(db_path) + "\n",
    )
    write_customer_model(str(project))
    return str(project), db_path


def write_customer_model(project_dir):
    write(
        os.path.join(project_dir, "models", "customer.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: integer\n",
    )


def write_client_model(project_dir, with_default):
    text = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: client\n"
        + "    renamed_from: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: integer\n"
        + "      - name: email\n"
        + "        type: string\n"
        + "        nullable: false\n"
    )
    if with_default:
        text += "        default: " + '"' + "'none'" + '"' + "\n"
    write(os.path.join(project_dir, "models", "customer.yml"), text)


def test_ac_dtask_028_required_column_on_renamed_table_with_rows(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project_dir, db_path = make_project(tmp_path)

    # Given that project applied once
    assert deploy_task.main(["apply", "--project-dir", project_dir]) == 0
    capsys.readouterr()

    # then row (1) inserted into main.customer
    con = duckdb.connect(db_path)
    try:
        con.execute("INSERT INTO main.customer (id) VALUES (1)")
    finally:
        con.close()

    # then the entity renamed to client and the required column email added
    write_client_model(project_dir, with_default=False)

    rc = deploy_task.main(["plan", "--project-dir", project_dir])
    captured = capsys.readouterr()
    assert rc == 1
    assert "Cannot add main.client.email: the table has rows" in captured.err

    # And with default 'none' on email, apply succeeds
    write_client_model(project_dir, with_default=True)
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    captured = capsys.readouterr()
    assert rc == 0, captured.err

    con = duckdb.connect(db_path)
    try:
        rows = con.execute("SELECT id, email FROM main.client").fetchall()
    finally:
        con.close()
    assert [tuple(r) for r in rows] == [(1, "none")]