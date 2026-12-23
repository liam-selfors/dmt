# hotdocs-criterion: sha256:f27ae0f51775201be012feffe68a72369f66ac2c788c4bf2915766afd28af472
import json
import os
import re
from pathlib import Path

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_project(root):
    project = root / "shop"
    project.mkdir()
    _write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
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
    _write(project / "profiles.yml", profiles)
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
        "        references: " + repr("ref('customer')").replace("\"", "\"") + "\n"
        "    checks:\n"
        "      - name: ck_bad\n"
        "        expression: " + repr("customer_id > no_such_fn(1)") + "\n"
    )
    _write(project / "models" / "shop.yml", model)
    return project


def _label_covers(label, index):
    m = re.fullmatch(r"\[(\d+)(?:-(\d+))?\]", label)
    if not m:
        return False
    first = int(m.group(1))
    last = int(m.group(2)) if m.group(2) else first
    return first <= index <= last


def test_ac_dtask_013_failed_create_table_reports_step(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _build_project(tmp_path)
    monkeypatch.chdir(tmp_path)

    rc = deploy_task.main(["apply", "--project-dir", str(project)])
    captured = capsys.readouterr()
    lines = [ln.rstrip("\r") for ln in (captured.out + "\n" + captured.err).splitlines()]

    assert rc == 1, captured.out + captured.err

    rr_path = project / "target" / "run_results.json"
    assert rr_path.is_file()
    rr = json.loads(rr_path.read_text(encoding="utf-8"))
    assert rr["command"] == "apply"
    assert rr["status"] == "error"
    elapsed = rr["elapsed_seconds"]
    assert isinstance(elapsed, (int, float))
    assert 0 <= elapsed <= 600

    failed = [
        r for r in rr["results"]
        if r.get("status") == "error"
        and str(r.get("sql", "")).startswith("CREATE TABLE main.orders")
    ]
    assert len(failed) == 1, rr["results"]
    i = failed[0]["index"]

    change_lines = [
        ln.strip() for ln in lines
        if ln.strip().startswith("[") and ln.strip().endswith("] error create table main.orders")
    ]
    assert change_lines, captured.out + captured.err
    labels = [ln.split(" ", 1)[0] for ln in change_lines]
    assert any(_label_covers(label, i) for label in labels), (labels, i)

    prefix = "Apply failed at step " + str(i) + ": "
    fail_lines = [ln.strip() for ln in lines if ln.strip().startswith(prefix)]
    assert fail_lines, captured.out + captured.err
    assert any("no_such_fn" in ln[len(prefix):] for ln in fail_lines), fail_lines