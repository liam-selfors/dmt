# hotdocs-criterion: sha256:fa1a9bd680aed0e4122fff77a0c2de4ffcb999b8ba1cdcce32715fa3657cba41
import os
import re

import pytest

import deploy_task


duckdb = pytest.importorskip("duckdb")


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


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(base, model_text):
    project_dir = os.path.join(str(base), "shop")
    os.makedirs(project_dir, exist_ok=True)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    _write(os.path.join(project_dir, "models", "customer.yml"), model_text)
    return project_dir, db_path


def _preflight_lines(out):
    return [line.rstrip() for line in out.splitlines() if line.startswith("Preflight: ")]


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)


def test_preflight_counts_existing_violations_then_passes_after_fix(tmp_path, capsys):
    project_dir, db_path = _make_project(tmp_path, ORIGINAL_MODEL)

    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    capsys.readouterr()
    assert rc == 0

    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            "INSERT INTO main.customer (id, email, name) VALUES "
            "(1, 'a@x', 'A'), (2, 'a@x', NULL), (3, 'c@x', 'C')"
        )
    finally:
        con.close()

    _write(os.path.join(project_dir, "models", "customer.yml"), CHANGED_MODEL)

    rc = deploy_task.main(["plan", "--project-dir", project_dir, "--preflight"])
    out = capsys.readouterr().out
    assert rc == 1, out
    assert "Preflight: 1 existing rows violate name on main.customer" in out, out

    lines = _preflight_lines(out)
    unique_lines = [
        line for line in lines
        if "existing rows violate" in line
        and "on main.customer" in line
        and "violate name on" not in line
    ]
    assert len(unique_lines) >= 1, out
    assert lines, out
    assert re.fullmatch(r"Preflight: [0-9]+ constraint\(s\) checked, 2 violated", lines[-1]), out

    con = duckdb.connect(database=db_path)
    try:
        con.execute("DELETE FROM main.customer WHERE id = 2")
    finally:
        con.close()

    rc = deploy_task.main(["plan", "--project-dir", project_dir, "--preflight"])
    out = capsys.readouterr().out
    assert rc == 0, out
    lines = _preflight_lines(out)
    assert lines, out
    assert lines[-1].endswith(", 0 violated"), out


def test_preflight_on_unapplied_project_checks_nothing(tmp_path, capsys):
    project_dir, _db_path = _make_project(tmp_path, CHANGED_MODEL)

    rc = deploy_task.main(["plan", "--project-dir", project_dir, "--preflight"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Preflight: 0 constraint(s) checked, 0 violated" in out, out