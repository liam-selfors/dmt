# hotdocs-criterion: sha256:d6490378a36275ef229aa1d226838003c298495c142a0298866e1a4cd0e1ad9d
"""AC-DTASK-028: a required column added to a table with rows is refused (E501)."""

import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_project(root):
    project_dir = os.path.join(root, "proj")
    os.makedirs(project_dir, exist_ok=True)
    db_path = os.path.join(root, "dev.duckdb")
    write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\nprofile: shop\n",
    )
    write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + json.dumps(db_path) + "\n",
    )
    write_model(project_dir, initial_model())
    return project_dir, db_path


def write_model(project_dir, text):
    write(os.path.join(project_dir, "models", "customer.yml"), text)


def initial_model():
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "        primary_key: true\n"
    )


def renamed_model(default=None):
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: client\n"
        "    renamed_from: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string\n"
        "        nullable: false\n"
    )
    if default is not None:
        text += "        default: " + json.dumps(default) + "\n"
    return text


def rebuild_model():
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    primary_key: [code]\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "        nullable: false\n"
        "      - name: code\n"
        "        type: string\n"
        "        nullable: false\n"
        "      - name: email\n"
        "        type: string\n"
        "        nullable: false\n"
    )


def insert_row(db_path):
    import duckdb

    con = duckdb.connect(db_path)
    try:
        con.execute("INSERT INTO main.customer (id) VALUES (1)")
    finally:
        con.close()


def read_rows(db_path, relation):
    import duckdb

    con = duckdb.connect(db_path)
    try:
        return [tuple(r) for r in con.execute("SELECT * FROM " + relation + " ORDER BY 1").fetchall()]
    finally:
        con.close()


def read_plan_json(project_dir):
    with open(os.path.join(project_dir, "target", "plan.json"), encoding="utf-8") as fh:
        return json.load(fh)


def e501_lines(stderr):
    return [line for line in stderr.splitlines() if "error E501:" in line]


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)


def apply_once_with_row(root, capsys):
    project_dir, db_path = make_project(root)
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    insert_row(db_path)
    return project_dir, db_path


def test_rename_and_required_column_refused_then_default_applies(tmp_path, capsys):
    project_dir, db_path = apply_once_with_row(str(tmp_path / "a"), capsys)

    write_model(project_dir, renamed_model())
    rc = deploy_task.main(["plan", "--project-dir", project_dir])
    out = capsys.readouterr()
    assert rc == 2, out.out + out.err
    assert "error E501: Cannot add main.client.email: the table has rows" in out.err

    plan = read_plan_json(project_dir)
    refusals = plan["refusals"]
    assert len(refusals) == 1
    assert refusals[0]["relation_key"] == "main.client"
    assert refusals[0]["column"] == "email"
    assert refusals[0]["code"] == "E501"

    write_model(project_dir, renamed_model(default="'none'"))
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    assert read_rows(db_path, "main.client") == [(1, "none")]


def test_rebuild_refuses_each_column_once(tmp_path, capsys):
    project_dir, db_path = apply_once_with_row(str(tmp_path / "b"), capsys)

    write_model(project_dir, rebuild_model())
    rc = deploy_task.main(["plan", "--project-dir", project_dir])
    out = capsys.readouterr()
    assert rc == 2, out.out + out.err

    lines = e501_lines(out.err)
    assert len(lines) == 2, out.err
    code_lines = [l for l in lines if "Cannot add main.customer.code:" in l]
    email_lines = [l for l in lines if "Cannot add main.customer.email:" in l]
    assert len(code_lines) == 1, out.err
    assert len(email_lines) == 1, out.err

    plan = read_plan_json(project_dir)
    refusals = plan["refusals"]
    assert len(refusals) == 2
    pairs = sorted((r["relation_key"], r["column"]) for r in refusals)
    assert pairs == [("main.customer", "code"), ("main.customer", "email")]
    assert all(r["code"] == "E501" for r in refusals)