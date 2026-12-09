# hotdocs-criterion: sha256:4030529a951067dcf7ea33a85b9d47a6d238255df9bc1ae02565c8d5da9bc26d
"""AC-DTASK-013: a failing CREATE TABLE step is reported per change and in run_results.json."""

import json
import re

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_YML = (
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
    "        references: ref('customer')\n"
    "    checks:\n"
    "      - name: ck_bad\n"
    "        expression: \"customer_id > no_such_fn(1)\"\n"
)


def _build_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(project / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles)
    models = project / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YML)
    return project


def _label_contains(label, i):
    m = re.fullmatch(r"\[(\d+)(?:-(\d+))?\]", label)
    if not m:
        return False
    first = int(m.group(1))
    last = int(m.group(2)) if m.group(2) else first
    return first <= i <= last


def test_ac_dtask_013_failed_create_table_reported(tmp_path, monkeypatch, capsys):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _build_project(tmp_path)
    monkeypatch.chdir(project)

    rc = deploy_task.main(["apply", "--project-dir", str(project)])
    captured = capsys.readouterr()
    out_lines = captured.out.splitlines()
    all_lines = out_lines + captured.err.splitlines()

    assert rc == 1, captured.out + captured.err

    rr_path = project / "target" / "run_results.json"
    assert rr_path.is_file()
    rr = json.loads(rr_path.read_text())
    assert rr["command"] == "apply"
    assert rr["status"] == "error"
    elapsed = rr["elapsed_seconds"]
    assert isinstance(elapsed, (int, float))
    assert 0 <= elapsed <= 600

    failing = [
        r for r in rr["results"]
        if field(r, "status") == "error"
        and str(field(r, "sql")).startswith("CREATE TABLE main.orders")
    ]
    assert len(failing) == 1, rr["results"]
    i = int(field(failing[0], "index"))

    change_lines = [
        line for line in out_lines
        if line.startswith("[") and line.endswith("] error create table main.orders")
    ]
    assert change_lines, captured.out
    assert any(
        _label_contains(line.split(" ", 1)[0], i) for line in change_lines
    ), (i, change_lines)

    prefix = "Apply failed at step " + str(i) + ": "
    failed_lines = [line for line in all_lines if line.startswith(prefix)]
    assert failed_lines, captured.out + captured.err
    assert any("no_such_fn" in line[len(prefix):] for line in failed_lines), failed_lines