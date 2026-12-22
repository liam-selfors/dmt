# hotdocs-criterion: sha256:d6b039def22c06d318d88f53313d89f5c4b6d4cd6c6c1c3ea3fc916f54867668
"""CS-SAFE-014: adding a NOT NULL column without a default to a non-empty
table is refused with E501 by both plan and apply; with a default it applies."""

import json
import os
import uuid

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


BASE_COLUMNS = (
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: name\n"
    "        type: string\n"
)


def model_text(extra_columns=""):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: item\n"
        "    columns:\n"
        + BASE_COLUMNS
        + extra_columns
    )


QTY_NO_DEFAULT = (
    "      - name: qty\n"
    "        type: integer\n"
    "        nullable: false\n"
)

QTY_WITH_DEFAULT = (
    "      - name: qty\n"
    "        type: integer\n"
    "        nullable: false\n"
    "        default: \"0\"\n"
)


def write_model(project_dir, text):
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    with open(os.path.join(models, "item.yml"), "w") as f:
        f.write(text)


def make_project(project_dir, adapter):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    info = {"adapter": adapter}
    if adapter == "duckdb":
        db_path = os.path.join(project_dir, "dev.duckdb")
        output = (
            "      type: duckdb\n"
            "      path: " + json.dumps(db_path) + "\n"
            "      schema: main\n"
        )
        info["path"] = db_path
        info["schema"] = "main"
    else:
        dsn = os.environ["DMT_TEST_POSTGRES_DSN"]
        schema = "dmt_cs_safe_014_" + uuid.uuid4().hex[:12]
        output = (
            "      type: postgres\n"
            "      dsn: " + json.dumps(dsn) + "\n"
            "      schema: " + json.dumps(schema) + "\n"
        )
        info["dsn"] = dsn
        info["schema"] = schema
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n" + output
        )
    write_model(project_dir, model_text())
    return info


def run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    code = deploy_task.main(
        [verb, *args, "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    captured = capfd.readouterr()
    return code, captured.out, captured.err


def db_execute(info, sql, fetch=False):
    if info["adapter"] == "duckdb":
        import duckdb

        con = duckdb.connect(database=info["path"])
        try:
            con.execute(sql)
            return con.fetchall() if fetch else None
        finally:
            con.close()
    else:
        import psycopg

        with psycopg.connect(info["dsn"], autocommit=True) as con:
            cur = con.execute(sql)
            return cur.fetchall() if fetch else None


def qualified_item(info):
    return '"' + info["schema"] + '".item'


def item_columns(info):
    rows = db_execute(
        info,
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = '" + info["schema"] + "' AND table_name = 'item'",
        fetch=True,
    )
    return [str(r[0]).lower() for r in rows]


def find_refusals(obj, out):
    if isinstance(obj, dict):
        if "code" in obj:
            out.append(obj)
        for v in obj.values():
            find_refusals(v, out)
    elif isinstance(obj, list):
        for v in obj:
            find_refusals(v, out)
    return out


@pytest.fixture(params=["duckdb", "postgres"])
def project(request, tmp_path):
    adapter = request.param
    if adapter == "postgres" and not os.environ.get("DMT_TEST_POSTGRES_DSN"):
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    info = make_project(project_dir, adapter)
    info["dir"] = project_dir
    yield info
    if adapter == "postgres":
        try:
            db_execute(info, 'DROP SCHEMA IF EXISTS "' + info["schema"] + '" CASCADE')
        except Exception:
            pass


def test_cs_safe_014_not_null_column_without_default_is_refused(project, capfd):
    project_dir = project["dir"]

    code, out, err = run(capfd, project_dir, "apply")
    assert code == 0, out + err

    db_execute(project, "INSERT INTO " + qualified_item(project) + " VALUES (1, 'a')")

    write_model(project_dir, model_text(QTY_NO_DEFAULT))

    plan_code, plan_out, plan_err = run(capfd, project_dir, "plan")
    assert plan_code == 2, plan_out + plan_err
    assert "error E501" in plan_err, plan_err
    assert "Cannot add" in plan_err, plan_err
    assert "item.qty" in plan_err, plan_err

    apply_code, apply_out, apply_err = run(capfd, project_dir, "apply")
    assert apply_code == 2, apply_out + apply_err
    assert "error E501" in apply_err, apply_err
    assert "Cannot add" in apply_err, apply_err
    assert "item.qty" in apply_err, apply_err

    plan_path = os.path.join(project_dir, "target", "plan.json")
    assert os.path.isfile(plan_path)
    with open(plan_path) as f:
        plan_doc = json.load(f)
    e501 = [r for r in find_refusals(plan_doc, []) if r.get("code") == "E501"]
    assert len(e501) == 1, plan_doc
    assert e501[0].get("column") == "qty", e501[0]

    assert "qty" not in item_columns(project)

    write_model(project_dir, model_text(QTY_WITH_DEFAULT))

    code, out, err = run(capfd, project_dir, "apply")
    assert code == 0, out + err
    assert "Converged" in out + err, out + err

    rows = db_execute(
        project,
        "SELECT id, qty FROM " + qualified_item(project) + " ORDER BY id",
        fetch=True,
    )
    assert [(int(r[0]), int(r[1])) for r in rows] == [(1, 0)]