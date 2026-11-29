# hotdocs-criterion: sha256:04db09716d4086a25287f35c77f90cab9765a32f473a08a0a1da826a180c4074
"""CS-GOV-001: dmt lint reports require-primary-key and require-description
for an entity that has neither, and exits 1."""

import compile_task
import deploy_task
import dmt_cli
import dmt_logging
import model_linter


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n",
        encoding="utf-8",
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "orders.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "      - name: amount\n"
        "        type: \"decimal(12,2)\"\n",
        encoding="utf-8",
    )


def test_cs_gov_001_lint_reports_missing_key_and_description(tmp_path, capfd):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir)

    dmt_logging.reset()
    capfd.readouterr()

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
        captured = capfd.readouterr()
        dmt_logging.reset()

    output = captured.out + captured.err

    assert code == 1, "expected exit 1, got " + repr(code) + "; output:\n" + output

    lines = output.splitlines()
    for rule in ("require-primary-key", "require-description"):
        assert rule in output, "rule " + repr(rule) + " not reported; output:\n" + output
        assert any(rule in line and "orders" in line for line in lines), (
            "rule " + repr(rule) + " not reported for entity orders; output:\n" + output
        )