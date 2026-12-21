# hotdocs-criterion: sha256:a84f3484f1f2f3836587895c5ecf7c0589a6787c0d1dfe6dcf6233262bdb0f9d
"""CS-GOV-001: dmt lint reports require-primary-key and require-description.

Given a project with an entity that has no primary key and no description
When "dmt lint" runs
Then it exits 1 and reports rule "require-primary-key" and rule
  "require-description" for that entity
"""

import compile_task


ENTITY = "orders_nokey"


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
        "  - name: " + ENTITY + "\n"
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

    rc = compile_task.main(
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

    assert rc == 1, "expected exit code 1, got " + repr(rc) + "; output:\n" + output

    assert "require-primary-key" in output, output
    assert "require-description" in output, output

    lines = output.splitlines()
    pk_lines = [
        line for line in lines if "require-primary-key" in line and ENTITY in line
    ]
    desc_lines = [
        line for line in lines if "require-description" in line and ENTITY in line
    ]
    assert pk_lines, (
        "no line reports require-primary-key for " + repr(ENTITY) + ":\n" + output
    )
    assert desc_lines, (
        "no line reports require-description for " + repr(ENTITY) + ":\n" + output
    )