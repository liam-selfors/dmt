# hotdocs-criterion: sha256:a76e0153ef1853a40e07c325b83af1cdae770c4b896c50a7a264c8fb48cb7e1e
import json

import duckdb

import deploy_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"


def model_yml(name_nullable_false):
    text = (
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
    if name_nullable_false:
        text += "        nullable: false\n"
    return text


def write_project(project_dir, db_path):
    (project_dir / "dmt_project.yml").write_text(PROJECT_YML)
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(str(db_path)) + "\n"
        "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles)
    models = project_dir / "models"
    models.mkdir()
    (models / "customer.yml").write_text(model_yml(False))


def test_ac_dtask_021_preflight_reports_not_null_violation_with_sample(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    db_path = tmp_path / "dev.duckdb"
    write_project(project_dir, db_path)
    monkeypatch.chdir(project_dir)
    d = str(project_dir)

    # Apply once.
    rc = deploy_task.main(["apply", "--project-dir", d])
    assert rc == 0, capsys.readouterr()
    capsys.readouterr()

    # Insert a row with a NULL name.
    con = duckdb.connect(str(db_path))
    try:
        con.execute("INSERT INTO main.customer (id, email, name) VALUES (2, 'b@x', NULL)")
    finally:
        con.close()

    # Change name to nullable: false.
    (project_dir / "models" / "customer.yml").write_text(model_yml(True))

    deploy_task.main(["plan", "--project-dir", d, "--preflight", "--sample-size", "1"])
    captured = capsys.readouterr()

    header = "Preflight: 1 existing rows violate name on main.customer"
    out = captured.out
    if header not in out.splitlines() and header in captured.err.splitlines():
        out = captured.err

    lines = out.splitlines()
    assert header in lines, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    i = lines.index(header)
    assert i + 1 < len(lines), out
    sample_line = lines[i + 1]
    assert sample_line.startswith("  "), repr(sample_line)
    row = json.loads(sample_line[2:])
    assert isinstance(row, dict)
    assert row["id"] == 2
    assert "name" in row
    assert row["name"] is None

    assert out.endswith("Preflight: 1 constraint(s) checked, 1 violated\n"), repr(out[-200:])