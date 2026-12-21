# hotdocs-criterion: sha256:23061a2d2fad3aa4a1fa30b3affbe5ff70831d7fbea8a8c6769405c9d3d91a8d
"""CS-GOV-001: dmt lint reports require-primary-key and require-description.

Given a project with an entity that has no primary key and no description
When "dmt lint" runs
Then it exits 1 and reports rule "require-primary-key" and rule
  "require-description" for that entity
"""

import compile_task
import dmt_logging


ENTITY = "orders"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(project_dir):
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    db_path = str((project_dir / "dev.duckdb").resolve())
    _write(
        project_dir / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    _write(
        project_dir / "models" / "orders.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: " + ENTITY + "\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "      - name: amount\n"
        "        type: \"decimal(12,2)\"\n",
    )


def _reset_logging():
    try:
        dmt_logging.reset()
    except Exception:
        pass


def test_cs_gov_001_lint_reports_missing_primary_key_and_description(tmp_path, capfd):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _make_project(project_dir)

    _reset_logging()
    try:
        rc = compile_task.main(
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
        _reset_logging()

    output = captured.out + "\n" + captured.err

    assert rc == 1, "expected exit code 1, got " + repr(rc) + "; output:\n" + output

    lines = output.splitlines()
    for rule in ("require-primary-key", "require-description"):
        assert rule in output, "rule " + repr(rule) + " not reported; output:\n" + output
        matching = [line for line in lines if rule in line and ENTITY in line]
        assert matching, (
            "rule " + repr(rule) + " not reported for entity " + repr(ENTITY)
            + "; output:\n" + output
        )