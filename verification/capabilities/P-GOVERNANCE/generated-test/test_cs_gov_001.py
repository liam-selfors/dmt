# hotdocs-criterion: sha256:5ad5face5261646e0a8194c07ad3bdb4c8283cf9dca24ba90d8331eef6c0ffd3
"""CS-GOV-001: dmt lint reports require-primary-key and require-description
for an entity that has neither a primary key nor a description, and exits 1."""

import os

import compile_task
import dmt_logging


ENTITY = "orders"


def write_project(project_dir):
    project_dir = os.path.abspath(str(project_dir))
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\n")
        f.write("config-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write("shop:\n")
        f.write("  target: dev\n")
        f.write("  outputs:\n")
        f.write("    dev:\n")
        f.write("      type: duckdb\n")
        f.write("      path: " + repr(os.path.join(project_dir, "dev.duckdb")) + "\n")
        f.write("      schema: main\n")
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    with open(os.path.join(models, "orders.yml"), "w") as f:
        f.write("version: 1\n")
        f.write("entities:\n")
        f.write("  - name: " + ENTITY + "\n")
        f.write("    columns:\n")
        f.write("      - name: order_id\n")
        f.write("        type: bigint\n")
        f.write("      - name: amount\n")
        f.write("        type: \"decimal(12,2)\"\n")
    return project_dir


def test_cs_gov_001_lint_reports_missing_primary_key_and_description(tmp_path, capfd):
    project_dir = write_project(tmp_path)

    try:
        dmt_logging.reset()
    except Exception:
        pass

    code = compile_task.main(
        ["lint", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )

    out, err = capfd.readouterr()
    output = out + "\n" + err

    assert code == 1, "expected exit code 1, got %r; output:\n%s" % (code, output)

    lines = output.splitlines()

    for rule in ("require-primary-key", "require-description"):
        assert rule in output, "rule %r not reported; output:\n%s" % (rule, output)
        matching = [line for line in lines if rule in line and ENTITY in line]
        assert matching, (
            "no output line reports rule %r for entity %r; output:\n%s"
            % (rule, ENTITY, output)
        )