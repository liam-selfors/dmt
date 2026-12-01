# hotdocs-criterion: sha256:05898d6172a1fb0dc44b146250b30fe8da4de512805a87d5e1e320e403255470
"""CS-GOV-001: dmt lint reports require-primary-key and require-description.

Given a project with an entity that has no primary key and no description
When "dmt lint" runs
Then it exits 1 and reports rule "require-primary-key" and rule
  "require-description" for that entity
"""

import compile_task
import deploy_task
import dmt_cli
import dmt_logging
import model_linter


ENTITY = "orders"


def write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" "config-version: 1\n", encoding="utf-8"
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
        "  - name: " + ENTITY + "\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "      - name: amount\n"
        "        type: \"decimal(12,2)\"\n",
        encoding="utf-8",
    )


def test_cs_gov_001_lint_reports_missing_primary_key_and_description(tmp_path, capfd):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    write_project(project_dir)

    capfd.readouterr()
    code = compile_task.main(
        [
            "lint",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    captured = capfd.readouterr()
    output = captured.out + "\n" + captured.err

    assert code == 1, "expected exit 1, got " + repr(code) + "; output:\n" + output

    lines = output.splitlines()
    for rule in ("require-primary-key", "require-description"):
        assert rule in output, "rule " + repr(rule) + " not reported; output:\n" + output
        matching = [line for line in lines if rule in line and ENTITY in line]
        assert matching, (
            "rule "
            + repr(rule)
            + " not reported for entity "
            + repr(ENTITY)
            + "; output:\n"
            + output
        )