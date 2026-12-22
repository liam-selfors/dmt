# hotdocs-criterion: sha256:21bc216ea29843985819855e0269d279b2d97711f6f3164ef86cf07130f435dd
"""CS-GOV-001: dmt lint reports require-primary-key and require-description.

Given a project with an entity that has no primary key and no description
When "dmt lint" runs
Then it exits 1 and reports rule "require-primary-key" and rule
  "require-description" for that entity
"""

import compile_task


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n"
    )
    duckdb_path = str((project_dir / "dev.duckdb").resolve())
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(duckdb_path) + "\n"
        "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir(parents=True, exist_ok=True)
    (models / "orders.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "      - name: amount\n"
        "        type: \"decimal(12,2)\"\n"
    )


def _reset_logging():
    try:
        import dmt_logging

        dmt_logging.reset()
    except Exception:
        pass


def test_cs_gov_001_lint_reports_missing_primary_key_and_description(tmp_path, capfd):
    project_dir = tmp_path / "shop"
    _write_project(project_dir)
    _reset_logging()

    try:
        code = compile_task.main(
            [
                "lint",
                "--project-dir",
                str(project_dir),
                "--profiles-dir",
                str(project_dir),
            ]
        )
    finally:
        _reset_logging()

    captured = capfd.readouterr()
    output = captured.out + captured.err

    assert code == 1, "expected exit code 1, got " + repr(code) + "; output:\n" + output

    lines = output.splitlines()
    pk_lines = [
        line for line in lines if "require-primary-key" in line and "orders" in line
    ]
    desc_lines = [
        line for line in lines if "require-description" in line and "orders" in line
    ]
    assert pk_lines, (
        "no line reports rule require-primary-key for entity orders; output:\n" + output
    )
    assert desc_lines, (
        "no line reports rule require-description for entity orders; output:\n" + output
    )