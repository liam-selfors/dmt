# hotdocs-criterion: sha256:c357a287cbb3bbc9e19657a9caaa01040b875d329c2c123b8be8c71f84fd2b8f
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


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(project_dir):
    _write(
        project_dir / "dmt_project.yml",
        "name: shop\n" + "config-version: 1\n",
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    _write(
        project_dir / "profiles.yml",
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
    )
    _write(
        project_dir / "models" / "orders.yml",
        "version: 1\n"
        + "entities:\n"
        + "  - name: " + ENTITY + "\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: bigint\n"
        + "      - name: order_total\n"
        + "        type: \"decimal(12,2)\"\n",
    )


def test_cs_gov_001_lint_reports_missing_primary_key_and_description(tmp_path, capsys):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _make_project(project_dir)

    try:
        dmt_logging.reset()
    except Exception:
        pass

    code = compile_task.main(
        [
            "lint",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err

    try:
        dmt_logging.reset()
    except Exception:
        pass

    assert code == 1, "expected exit 1, got " + repr(code) + "; output:\n" + output

    assert "require-primary-key" in output, output
    assert "require-description" in output, output

    lines = output.splitlines()
    pk_lines = [l for l in lines if "require-primary-key" in l]
    desc_lines = [l for l in lines if "require-description" in l]
    assert any(ENTITY in l for l in pk_lines), (
        "require-primary-key not reported for " + repr(ENTITY) + ":\n" + output
    )
    assert any(ENTITY in l for l in desc_lines), (
        "require-description not reported for " + repr(ENTITY) + ":\n" + output
    )