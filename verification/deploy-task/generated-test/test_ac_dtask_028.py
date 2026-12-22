# hotdocs-criterion: sha256:384eaba1e4a2acffbe5ef2e58ae64d37597ea907a1676203bebd6c56f86eb11b
import json
import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _setup_project(root):
    project_dir = os.path.join(str(root), "proj")
    os.makedirs(project_dir, exist_ok=True)
    db_path = os.path.join(str(root), "dev.duckdb")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n" + "profile: shop\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n",
    )
    return project_dir, db_path


def _model_initial():
    return (
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
    )


def _model_renamed(with_default):
    text = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: client\n"
        + "    renamed_from: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string\n"
        + "        nullable: false\n"
    )
    if with_default:
        text = text + "        default: " + json.dumps("'none'") + "\n"
    return text


def test_ac_dtask_028_refuses_required_column_on_renamed_table_with_rows(tmp_path, capsys, monkeypatch):
    import duckdb

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir, db_path = _setup_project(tmp_path)
    model_path = os.path.join(project_dir, "models", "customer.yml")
    _write(model_path, _model_initial())

    # Given: applied once
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    # Then row (1) inserted into main.customer
    con = duckdb.connect(db_path)
    try:
        con.execute("INSERT INTO main.customer (id) VALUES (1)")
    finally:
        con.close()

    # Then the entity renamed to client and a required column added
    _write(model_path, _model_renamed(False))

    rc = deploy_task.main(["plan", "--project-dir", project_dir])
    out = capsys.readouterr()
    assert rc == 2, out.out + out.err
    assert "error E501: Cannot add main.client.email: the table has rows" in out.err

    plan_json_path = os.path.join(project_dir, "target", "plan.json")
    assert os.path.isfile(plan_json_path)
    with open(plan_json_path, encoding="utf-8") as fh:
        plan_doc = json.load(fh)
    refusals = plan_doc["refusals"]
    assert any(
        field(r, "relation_key") == "main.client" and field(r, "column") == "email"
        for r in refusals
    ), refusals

    # And with default 'none' on email, apply succeeds and fills the row
    _write(model_path, _model_renamed(True))
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    con = duckdb.connect(db_path)
    try:
        rows = con.execute("SELECT id, email FROM main.client ORDER BY id").fetchall()
    finally:
        con.close()
    assert [tuple(r) for r in rows] == [(1, "none")]