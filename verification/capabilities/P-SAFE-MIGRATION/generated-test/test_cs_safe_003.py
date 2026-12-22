# hotdocs-criterion: sha256:a127a8f7dfa126f5e9440a319687c3c88d338286f05f951705af494779bf0b6a
import json
import os
import uuid

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_TEMPLATE_HEAD = (
    "version: 1\n"
    "entities:\n"
    "  - name: time_entry\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: hours\n"
    "        type: integer\n"
    "    checks:\n"
    "      - expression: "
)


def write_model(project_dir, expression):
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    text = MODEL_TEMPLATE_HEAD + json.dumps(expression) + "\n"
    with open(os.path.join(models, "time_entry.yml"), "w") as fh:
        fh.write(text)


def write_project(project_dir, output_lines):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    text = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for key, value in output_lines:
        text = text + "      " + key + ": " + json.dumps(value) + "\n"
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(text)


def run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, (captured.out or "") + "\n" + (captured.err or "")


@pytest.fixture(params=["duckdb", "postgres"])
def project(request, tmp_path, monkeypatch):
    adapter = request.param
    project_dir = str(tmp_path.resolve() / "proj")
    os.makedirs(project_dir)
    monkeypatch.chdir(project_dir)
    if adapter == "duckdb":
        write_project(project_dir, [
            ("type", "duckdb"),
            ("path", os.path.join(project_dir, "dev.duckdb")),
            ("schema", "main"),
        ])
        write_model(project_dir, "hours > 0 and hours <= 24")
        yield project_dir
        return
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_safe_003_" + uuid.uuid4().hex[:12]
    write_project(project_dir, [
        ("type", "postgres"),
        ("dsn", dsn),
        ("schema", schema),
    ])
    write_model(project_dir, "hours > 0 and hours <= 24")
    try:
        yield project_dir
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass


def test_cs_safe_003_changed_check_shows_new_and_old_expression(project, capfd):
    project_dir = project

    code, out = run(capfd, project_dir, "apply")
    assert code == 0, out
    assert "Converged" in out, out

    code, out = run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert code == 0, out

    write_model(project_dir, "hours > 0 and hours <= 20")

    code, out = run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert code == 2, out

    step_lines = [
        line.rstrip() for line in out.splitlines()
        if line.lstrip().startswith("-- [")
    ]
    assert step_lines, out
    assert any("20" in line for line in step_lines), out
    assert any("24" in line for line in step_lines), out

    seen = set()
    duplicates = []
    for line in step_lines:
        key = line.strip()
        if key in seen:
            duplicates.append(key)
        seen.add(key)
    assert not duplicates, "repeated step lines: " + repr(duplicates) + "\n" + out