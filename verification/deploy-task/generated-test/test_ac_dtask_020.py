# hotdocs-criterion: sha256:1a3bad8d36313eb4a14be2f19d9bbc61fc8830189da6101eb7e69e3d72d6ff53
import os
import re

import pytest

import deploy_task


ORIGINAL_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "      - name: name\n"
    "        type: string\n"
)

CHANGED_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "        unique: true\n"
    "      - name: name\n"
    "        type: string\n"
    "        nullable: false\n"
)


def write_project(root, model_text):
    project_dir = os.path.join(str(root), "shop")
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    db_path = os.path.join(project_dir, "dev.duckdb")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(db_path) + "\n"
            "      schema: main\n"
        )
    write_model(project_dir, model_text)
    return project_dir, db_path


def write_model(project_dir, model_text):
    with open(os.path.join(project_dir, "models", "customer.yml"), "w") as f:
        f.write(model_text)


def preflight_lines(out):
    return [line.rstrip() for line in out.splitlines() if line.startswith("Preflight: ")]


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)


def test_preflight_reports_violations_then_passes_after_fix(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir, db_path = write_project(tmp_path, ORIGINAL_MODEL)

    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    capsys.readouterr()
    assert rc == 0

    con = duckdb.connect(db_path)
    try:
        con.execute(
            "INSERT INTO main.customer (id, email, name) VALUES "
            "(1, 'a@x', 'A'), (2, 'a@x', NULL), (3, 'c@x', 'C')"
        )
    finally:
        con.close()

    write_model(project_dir, CHANGED_MODEL)

    rc = deploy_task.main(["plan", "--project-dir", project_dir, "--preflight"])
    out = capsys.readouterr().out
    assert rc == 1, out
    assert "Preflight: 1 existing rows violate name on main.customer" in out, out

    lines = preflight_lines(out)
    others = [
        line for line in lines
        if "existing rows violate" in line
        and "on main.customer" in line
        and "violate name on" not in line
    ]
    assert others, out
    assert lines, out
    assert re.fullmatch(r"Preflight: [0-9]+ constraint\(s\) checked, 2 violated", lines[-1]), out

    con = duckdb.connect(db_path)
    try:
        con.execute("DELETE FROM main.customer WHERE id = 2")
    finally:
        con.close()

    rc = deploy_task.main(["plan", "--project-dir", project_dir, "--preflight"])
    out = capsys.readouterr().out
    assert rc == 0, out
    lines = preflight_lines(out)
    assert lines, out
    assert lines[-1].endswith(", 0 violated"), out


def test_preflight_on_unapplied_project_checks_nothing(tmp_path, capsys):
    pytest.importorskip("duckdb")
    project_dir, _ = write_project(tmp_path, CHANGED_MODEL)

    rc = deploy_task.main(["plan", "--project-dir", project_dir, "--preflight"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Preflight: 0 constraint(s) checked, 0 violated" in out, out