# hotdocs-criterion: sha256:41c0e78d668800a09124241ff5e189d41577b9f2e75d87b1ddd6b95e8e0b8429
import compile_task
import deploy_task
import dmt_cli
import dmt_logging
import model_linter


ENTITY = "widget_log"


def _write_project(project_dir):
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
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / (ENTITY + ".yml")).write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: " + ENTITY + "\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "      - name: label\n"
        + "        type: string\n"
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
    output = captured.out + captured.err

    assert rc == 1, output
    assert "require-primary-key" in output, output
    assert "require-description" in output, output
    assert ENTITY in output, output

    lines = output.splitlines()
    assert any(
        "require-primary-key" in line and ENTITY in line for line in lines
    ), output
    assert any(
        "require-description" in line and ENTITY in line for line in lines
    ), output