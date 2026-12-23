# hotdocs-criterion: sha256:e01762e1d7308d2bce8865b472d3b0d241aa5a5960ef7e7b9d4567bee81b88db
import json
import os
import re

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(project_dir):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    db_path = os.path.join(project_dir, "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(profiles)
    model = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: " + repr("ref('customer')") + "\n"
        "    checks:\n"
        "      - name: ck_bad\n"
        "        expression: " + repr("customer_id > no_such_fn(1)") + "\n"
    )
    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as f:
        f.write(model)


def test_ac_dtask_013_failed_create_table_reports_step(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    _write_project(project_dir)
    monkeypatch.chdir(project_dir)

    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    captured = capsys.readouterr()
    out_lines = [line.rstrip() for line in captured.out.splitlines()]
    all_lines = out_lines + [line.rstrip() for line in captured.err.splitlines()]

    assert rc == 1, captured.out + "\n" + captured.err

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path)
    with open(rr_path) as f:
        rr = json.load(f)

    assert rr["command"] == "apply"
    assert rr["status"] == "error"
    elapsed = rr["elapsed_seconds"]
    assert isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool)
    assert 0 <= elapsed <= 600

    failing = [
        r for r in rr["results"]
        if field(r, "status") == "error"
        and str(field(r, "sql")).startswith("CREATE TABLE main.orders")
    ]
    assert len(failing) == 1, rr["results"]
    i = int(field(failing[0], "index"))

    suffix = "] error create table main.orders"
    group_lines = [
        line.strip() for line in all_lines
        if line.strip().startswith("[") and line.strip().endswith(suffix)
    ]
    assert len(group_lines) >= 1, captured.out
    found = False
    for line in group_lines:
        label = line[: len(line) - len(suffix) + 1]
        m = re.fullmatch(r"\[(\d+)(?:-(\d+))?\]", label)
        if not m:
            continue
        first = int(m.group(1))
        last = int(m.group(2)) if m.group(2) else first
        if first <= i <= last:
            found = True
            break
    assert found, (i, group_lines)

    prefix = "Apply failed at step " + str(i) + ": "
    failed_lines = [line.strip() for line in all_lines if line.strip().startswith(prefix)]
    assert failed_lines, captured.out + "\n" + captured.err
    assert any("no_such_fn" in line[len(prefix):] for line in failed_lines), failed_lines