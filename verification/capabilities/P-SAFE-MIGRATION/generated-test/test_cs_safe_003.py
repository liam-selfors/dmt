# hotdocs-criterion: sha256:7c7417b7810c0d82b75daa642b8916ab416092cb64b0ae5498cc05156a0cf15e
import json
import os
import uuid

import pytest

import deploy_task


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _model_text(expression):
    return (
        "version: 1\n"
        + "entities:\n"
        + "  - name: time_entry\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: hours\n"
        + "        type: integer\n"
        + "    checks:\n"
        + "      - expression: " + json.dumps(expression) + "\n"
    )


def _profiles_text(project_dir, adapter, dsn=None, schema=None):
    text = "shop:\n" + "  target: dev\n" + "  outputs:\n" + "    dev:\n"
    if adapter == "duckdb":
        text += (
            "      type: duckdb\n"
            + "      path: " + json.dumps(os.path.join(project_dir, "dev.duckdb")) + "\n"
            + "      schema: main\n"
        )
    else:
        text += (
            "      type: postgres\n"
            + "      dsn: " + json.dumps(dsn) + "\n"
            + "      schema: " + json.dumps(schema) + "\n"
        )
    return text


def _drop_pg_schema(dsn, schema):
    try:
        import psycopg
    except ImportError:
        return
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


@pytest.fixture(params=["duckdb", "postgres"])
def project(request, tmp_path):
    adapter = request.param
    project_dir = str(tmp_path / "proj")
    os.makedirs(os.path.join(project_dir, "models"))
    dsn = None
    schema = None
    if adapter == "postgres":
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        schema = "dmt_cs_safe_003_" + uuid.uuid4().hex[:12]
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        _profiles_text(project_dir, adapter, dsn, schema),
    )
    _write(
        os.path.join(project_dir, "models", "time_entry.yml"),
        _model_text("hours > 0 and hours <= 24"),
    )
    yield project_dir
    if adapter == "postgres":
        _drop_pg_schema(dsn, schema)


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _plan_lines(output):
    return [ln.strip() for ln in output.splitlines() if ln.strip().startswith("-- [")]


def test_cs_safe_003_changed_check_shows_new_and_old_once(project, capfd):
    code, out = _run(capfd, project, "apply")
    assert code == 0, out
    assert "Converged" in out, out

    code, out = _run(capfd, project, "plan", "--detailed-exitcode")
    assert code == 0, out

    _write(
        os.path.join(project, "models", "time_entry.yml"),
        _model_text("hours > 0 and hours <= 20"),
    )

    code, out = _run(capfd, project, "plan", "--detailed-exitcode")
    assert code == 2, out

    lines = _plan_lines(out)
    assert lines, out
    assert any("20" in ln for ln in lines), out
    assert any("24" in ln for ln in lines), out
    assert len(lines) == len(set(lines)), out