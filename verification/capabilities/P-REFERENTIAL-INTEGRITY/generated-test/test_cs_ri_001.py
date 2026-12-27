# hotdocs-criterion: sha256:e18d96b68e8d51a36b6c672aa62e3bddbecffdbc6f62a36c7973177867f99505
import json
from pathlib import Path

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        references: \"ref('customer')\"\n"
    )
    return db_path


def _common(project_dir):
    return ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]


def test_cs_ri_001_duckdb_fk_orphan_fails_dmt_test(tmp_path, capfd):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = _write_project(project_dir)

    rc = deploy_task.main(["apply"] + _common(project_dir))
    apply_out = capfd.readouterr()
    assert rc == 0, apply_out.out + apply_out.err

    import duckdb

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.orders (id, customer_id) VALUES (1, 99)")
    finally:
        con.close()

    rc = deploy_task.main(["test"] + _common(project_dir))
    captured = capfd.readouterr()
    output = captured.out + captured.err
    assert rc == 1, output

    run_results_path = project_dir / "target" / "run_results.json"
    assert run_results_path.is_file(), output
    run_results = json.loads(run_results_path.read_text())
    assert field(run_results, "command") == "test"
    assert field(run_results, "status") == "fail"

    results = field(run_results, "results")
    fk_failures = [
        r for r in results
        if field(r, "kind") == "foreign_key"
        and field(r, "unique_id") == "entity.shop.orders"
        and field(r, "status") == "fail"
    ]
    assert len(fk_failures) == 1, results
    failing = fk_failures[0]
    assert field(failing, "failures") == 1
    assert field(failing, "mode") == "test"

    others_failing = [
        r for r in results
        if field(r, "status") != "pass" and r is not failing
    ]
    assert others_failing == [], others_failing

    constraint_name = field(failing, "constraint")
    assert constraint_name
    assert constraint_name in output, output