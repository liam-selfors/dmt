# hotdocs-criterion: sha256:c8cb3464001dd79cea51e0d12e48639bbc58f2ba976f5035f91815fb478f2463
import json
import re
from pathlib import Path

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_project(root):
    project_dir = root / "proj"
    project_dir.mkdir()
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    db_path = str(project_dir / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    _write(project_dir / "profiles.yml", profiles)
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
        "        references: \"ref('customer')\"\n"
        "    checks:\n"
        "      - name: ck_bad\n"
        "        expression: \"customer_id > no_such_fn(1)\"\n"
    )
    _write(project_dir / "models" / "shop.yml", model)
    return project_dir


def test_apply_step_failure_output_and_run_results(tmp_path, capsys, monkeypatch):
    pytest.importorskip("duckdb")
    project_dir = _build_project(tmp_path)
    monkeypatch.chdir(project_dir)

    rc = deploy_task.main(
        [
            "apply",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    captured = capsys.readouterr()
    out = captured.out

    assert rc == 1, "stdout:\n" + out + "\nstderr:\n" + captured.err

    lines = out.splitlines()
    step_index = None
    for line in lines:
        m = re.match(r"^\s*(\d+) error create table main\.orders\s*$", line)
        if m:
            step_index = m.group(1)
            break
    assert step_index is not None, "no error step line for main.orders in:\n" + out

    prefix = "Apply failed at step " + step_index + ": "
    fail_pos = None
    for i, line in enumerate(lines):
        if line.startswith(prefix):
            fail_pos = i
            break
    assert fail_pos is not None, "no failure line with step " + step_index + " in:\n" + out
    # The message follows the prefix; a driver message may span several lines.
    message = lines[fail_pos][len(prefix):] + "\n" + "\n".join(lines[fail_pos + 1:])
    assert "no_such_fn" in message

    results_path = project_dir / "target" / "run_results.json"
    assert results_path.is_file()
    data = json.loads(results_path.read_text(encoding="utf-8"))
    assert field(data, "command") == "apply"
    assert field(data, "status") == "error"
    elapsed = field(data, "elapsed_seconds")
    assert isinstance(elapsed, (int, float))
    assert 0 <= elapsed <= 600