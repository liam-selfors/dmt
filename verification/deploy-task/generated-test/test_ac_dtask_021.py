# hotdocs-criterion: sha256:0835be6615e4ea6b45a07d83189caffc94adc4faca7080e688ef196645c58b6b
import json
import os

import pytest

import deploy_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _model_text(name_not_null):
    name_line = "      - {name: name, type: string" + (", nullable: false" if name_not_null else "") + "}\n"
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - {name: id, type: bigint, primary_key: true}\n"
        "      - {name: email, type: string}\n"
        + name_line
    )


def test_ac_dtask_021_preflight_reports_violating_sample_rows(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project = tmp_path / "shop"
    project.mkdir()
    d = str(project)
    db_path = str(project / "dev.duckdb")

    _write(os.path.join(d, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    _write(
        os.path.join(d, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    model_path = os.path.join(d, "models", "customer.yml")
    _write(model_path, _model_text(False))

    # Apply once.
    rc = deploy_task.main(["apply", "--project-dir", d])
    assert rc == 0, capsys.readouterr()

    # Insert a row with a NULL name.
    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id, email, name) VALUES (2, 'b@x', NULL)")
    finally:
        con.close()

    # Change name to nullable: false.
    _write(model_path, _model_text(True))

    capsys.readouterr()
    deploy_task.main(["plan", "--project-dir", d, "--preflight", "--sample-size", "1"])
    out = capsys.readouterr().out

    lines = out.split("\n")
    header = "Preflight: 1 existing rows violate name on main.customer"
    assert header in lines, out
    idx = lines.index(header)
    assert idx + 1 < len(lines), out
    sample_line = lines[idx + 1]
    assert sample_line.startswith("  "), out
    row = json.loads(sample_line[2:])
    assert isinstance(row, dict)
    assert row["id"] == 2
    assert "name" in row and row["name"] is None

    assert out.endswith("Preflight: 1 constraint(s) checked, 1 violated\n"), out