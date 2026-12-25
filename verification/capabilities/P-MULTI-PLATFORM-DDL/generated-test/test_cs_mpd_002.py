# hotdocs-criterion: sha256:4b6bb14bd7e261669a2da3474c2a939e5b2076ccf69733ac73460e7cf77cfdf2
import io
import json
import contextlib
from pathlib import Path

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    dev_path = str(project_dir / "dev.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(dev_path) + "\n"
        + "      schema: main\n"
        + "    synapse:\n"
        + "      type: synapse\n"
        + "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles)
    models = project_dir / "models"
    models.mkdir()
    model = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string(320)\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "        references: \"ref('customer')\"\n"
        + "      - name: amount\n"
        + "        type: \"decimal(12,2)\"\n"
    )
    (models / "shop.yml").write_text(model)


def run_dmt(argv):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = deploy_task.main(argv)
    return code, out.getvalue() + err.getvalue()


def test_cs_mpd_002_synapse_foreign_key_is_test_mode(tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    write_project(project_dir)

    code, output = run_dmt(
        [
            "plan",
            "--offline",
            "--target",
            "synapse",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    assert code == 0, output

    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), output
    plan = json.loads(plan_path.read_text())

    steps = field(plan, "steps")
    assert steps, "plan has no steps"
    for step in steps:
        sql = field(step, "sql") or ""
        assert "FOREIGN KEY" not in sql.upper(), sql

    plan_sql_path = project_dir / "target" / "plan.sql"
    if plan_sql_path.is_file():
        assert "FOREIGN KEY" not in plan_sql_path.read_text().upper()

    enforcement = field(plan, "enforcement")
    orders_key = None
    for key in enforcement:
        if key == "entity.shop.orders" or key.endswith(".orders"):
            orders_key = key
            break
    assert orders_key is not None, enforcement
    orders_modes = enforcement[orders_key]

    fk_modes = {
        name: mode
        for name, mode in orders_modes.items()
        if "fk" in name.lower() or "customer" in name.lower()
    }
    assert fk_modes, orders_modes
    assert "test" in fk_modes.values(), orders_modes