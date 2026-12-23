# hotdocs-criterion: sha256:7d387fcd3309b5a6e1e4062b9d871fd182dd31dfd454fc2bf331330d98fb231b
import json
import os

import pytest

import deploy_task


MODEL_BASE = (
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

MODEL_NOT_NULL = MODEL_BASE + "        nullable: false\n"


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "models").mkdir()
    _write(str(project / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    db_path = str(project / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    _write(str(project / "profiles.yml"), profiles)
    _write(str(project / "models" / "customer.yml"), MODEL_BASE)
    return project, db_path


def test_ac_dtask_021_preflight_prints_violation_and_sample(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project, db_path = _make_project(tmp_path)
    monkeypatch.chdir(str(project))
    d = str(project)

    rc = deploy_task.main(["apply", "--project-dir", d])
    captured = capsys.readouterr()
    assert rc == 0, captured.out + captured.err

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id, email, name) VALUES (2, 'b@x', NULL)")
    finally:
        con.close()

    _write(os.path.join(d, "models", "customer.yml"), MODEL_NOT_NULL)

    deploy_task.main(["plan", "--project-dir", d, "--preflight", "--sample-size", "1"])
    captured = capsys.readouterr()

    header = "Preflight: 1 existing rows violate name on main.customer"
    if header in captured.out:
        output = captured.out
    else:
        output = captured.err
    assert header in output, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err

    lines = output.split("\n")
    idx = next(i for i, line in enumerate(lines) if line.rstrip() == header)
    assert idx + 1 < len(lines)
    sample_line = lines[idx + 1]
    assert sample_line.startswith("  "), repr(sample_line)
    row = json.loads(sample_line[2:])
    assert isinstance(row, dict)
    assert row.get("id") == 2
    assert "name" in row
    assert row["name"] is None

    assert output.endswith("Preflight: 1 constraint(s) checked, 1 violated\n"), repr(output[-200:])