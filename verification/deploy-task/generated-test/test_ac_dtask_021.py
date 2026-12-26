# hotdocs-criterion: sha256:6f0f8071c1de2a2f020a10a2caaa0bc3ebd7dce91cdbbd4bcc11b5c10b302683
import json
import os

import duckdb

import deploy_task


MODEL_NULLABLE = (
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

MODEL_NOT_NULL = (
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
    "        nullable: false\n"
)


def _write_project(project_dir, db_path):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + json.dumps(db_path) + "\n"
            "      schema: main\n"
        )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "models", "customer.yml"), "w") as f:
        f.write(MODEL_NULLABLE)


def test_ac_dtask_021_preflight_reports_sample_row_and_summary(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    db_path = str(tmp_path / "shop" / "dev.duckdb")
    _write_project(project_dir, db_path)

    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    assert rc == 0, capsys.readouterr()

    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id, email, name) VALUES (2, 'b@x', NULL)")
    finally:
        con.close()

    with open(os.path.join(project_dir, "models", "customer.yml"), "w") as f:
        f.write(MODEL_NOT_NULL)

    capsys.readouterr()
    deploy_task.main(
        ["plan", "--project-dir", project_dir, "--preflight", "--sample-size", "1"]
    )
    out = capsys.readouterr().out

    header = "Preflight: 1 existing row violates name on main.customer"
    lines = out.splitlines()
    assert header in lines, out
    idx = lines.index(header)
    assert idx + 1 < len(lines), out
    sample_line = lines[idx + 1]
    assert sample_line.startswith("  "), sample_line
    row = json.loads(sample_line[2:])
    assert isinstance(row, dict), sample_line
    assert row.get("id") == 2, row
    assert "name" in row and row["name"] is None, row

    assert out.endswith("Preflight: 1 constraint(s) checked, 1 violated\n"), out