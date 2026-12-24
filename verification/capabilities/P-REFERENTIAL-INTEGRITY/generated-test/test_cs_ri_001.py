# hotdocs-criterion: sha256:eed89938d8843ac67f70c9afe8f161074f81ab374d9ab12ca924ebc17ae0e192
import json
import os

import duckdb

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(project_dir):
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    _write(
        os.path.join(project_dir, "models", "shop.yml"),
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
        "        references: \"ref('customer')\"\n",
    )
    return db_path


def _common(project_dir):
    return ["--project-dir", project_dir, "--profiles-dir", project_dir]


def test_cs_ri_001_orphan_order_fails_foreign_key_test(tmp_path, capfd):
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    db_path = _make_project(project_dir)

    rc = deploy_task.main(["apply"] + _common(project_dir))
    out, err = capfd.readouterr()
    assert rc == 0, "apply failed:\n" + out + err

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (1, 99)")
        rows = con.execute("SELECT COUNT(*) FROM main.customer").fetchall()
        assert rows[0][0] == 0
    finally:
        con.close()

    rc = deploy_task.main(["test"] + _common(project_dir))
    out, err = capfd.readouterr()
    output = out + err
    assert rc == 1, "expected exit 1, got " + repr(rc) + ":\n" + output

    run_results_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(run_results_path)
    with open(run_results_path, encoding="utf-8") as fh:
        run_results = json.load(fh)
    assert field(run_results, "status") == "fail"

    results = field(run_results, "results")
    failing = [r for r in results if field(r, "status") == "fail"]
    assert len(failing) == 1, repr(failing)
    fk = failing[0]
    assert field(fk, "kind") == "foreign_key"
    assert field(fk, "mode") == "test"
    assert field(fk, "unique_id") == "entity.shop.orders"
    assert field(fk, "failures") == 1

    constraint = field(fk, "constraint")
    assert constraint
    assert constraint in output, output
    assert "1" in output