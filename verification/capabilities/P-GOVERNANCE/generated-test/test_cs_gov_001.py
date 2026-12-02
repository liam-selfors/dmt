# hotdocs-criterion: sha256:fa3eedb7e5c0f7af900fb1c7cd31f21d969e27d1b5089a5f51cc20dfe7bb11c7
"""CS-GOV-001: dmt lint reports require-primary-key and require-description
for an entity that has neither a primary key nor a description, and exits 1."""

import compile_task

try:
    import dmt_logging
except Exception:  # pragma: no cover - logging module optional for this test
    dmt_logging = None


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
        project_dir / "models" / (ENTITY + ".yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: " + ENTITY + "\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "      - name: amount\n"
        "        type: \"decimal(12,2)\"\n",
    )


def test_cs_gov_001_lint_reports_missing_primary_key_and_description(tmp_path, capsys):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _make_project(project_dir)

    if dmt_logging is not None:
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

    assert code == 1, "expected exit code 1, got " + repr(code) + "\noutput:\n" + output

    assert "require-primary-key" in output, output
    assert "require-description" in output, output

    lines = output.splitlines()
    for rule in ("require-primary-key", "require-description"):
        assert any(rule in line and ENTITY in line for line in lines), (
            "no output line reports rule " + repr(rule) + " for entity "
            + repr(ENTITY) + "\noutput:\n" + output
        )