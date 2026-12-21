# hotdocs-criterion: sha256:04a32a36d89b35dc25dc43936d277f59eaabbc690e1ea7150d4c9926d1dfa74f
"""CS-SAFE-003: a changed entity check is planned so the reader sees the
new expression and the old one, with no duplicated step label lines."""

import json
import os
import uuid

import pytest

import deploy_task


CHECK_OLD = "hours > 0 and hours <= 24"
CHECK_NEW = "hours > 0 and hours <= 20"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _yaml_str(value):
    # A JSON double-quoted string is a valid YAML double-quoted scalar.
    return json.dumps(value)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_model(project_dir, check_expression):
    text = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: time_entry\n"
        + "    checks:\n"
        + "      - expression: " + _yaml_str(check_expression) + "\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: hours\n"
        + "        type: integer\n"
    )
    _write(project_dir / "models" / "time_entry.yml", text)


def _write_project(project_dir, adapter, dsn=None, schema=None):
    _write(
        project_dir / "dmt_project.yml",
        "name: shop\n" + "config-version: 1\n",
    )
    if adapter == "duckdb":
        output = (
            "    dev:\n"
            + "      type: duckdb\n"
            + "      path: " + _yaml_str(str(project_dir / "dev.duckdb")) + "\n"
            + "      schema: main\n"
        )
    else:
        output = (
            "    dev:\n"
            + "      type: postgres\n"
            + "      dsn: " + _yaml_str(dsn) + "\n"
            + "      schema: " + _yaml_str(schema) + "\n"
        )
    _write(
        project_dir / "profiles.yml",
        "shop:\n" + "  target: dev\n" + "  outputs:\n" + output,
    )
    _write_model(project_dir, CHECK_OLD)


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, (captured.out or "") + (captured.err or "")


def _drop_pg_schema(dsn, schema):
    try:
        import psycopg
    except Exception:
        return
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema.replace('"', '""') + '" CASCADE')
    except Exception:
        pass


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_003_changed_check_shows_new_and_old(adapter, tmp_path, capfd, monkeypatch):
    dsn = None
    schema = None
    if adapter == "postgres":
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        schema = "dmt_cs_safe_003_" + uuid.uuid4().hex[:12]

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir, adapter, dsn=dsn, schema=schema)
    monkeypatch.chdir(project_dir)

    try:
        code, out = _run(capfd, project_dir, "apply")
        assert code == 0, "apply exited " + repr(code) + ":\n" + out
        assert "Converged" in out, out

        code, out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert code == 0, "first plan exited " + repr(code) + ":\n" + out

        _write_model(project_dir, CHECK_NEW)

        code, out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert code == 2, "second plan exited " + repr(code) + ":\n" + out

        label_lines = [
            line.strip() for line in out.splitlines()
            if line.lstrip().startswith("-- [")
        ]
        assert label_lines, "no '-- [' lines in plan output:\n" + out
        assert any("20" in line for line in label_lines), (
            "no '-- [' line shows the new check (20):\n" + out
        )
        assert any("24" in line for line in label_lines), (
            "no '-- [' line shows the old check (24):\n" + out
        )
        duplicates = sorted({l for l in label_lines if label_lines.count(l) > 1})
        assert not duplicates, (
            "'-- [' lines appear more than once: " + repr(duplicates) + "\n" + out
        )
    finally:
        if adapter == "postgres":
            _drop_pg_schema(dsn, schema)