# hotdocs-criterion: sha256:1dbd37b8abd4528fc95d5b37129a6812d413589f98cf87c00506ec9d6062c9b7
import json
import os
import re

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root):
    project_dir = str(root / "proj")
    os.makedirs(project_dir, exist_ok=True)
    _write(os.path.join(project_dir, "dmt_project.yml"),
           "name: shop\nconfig-version: 1\n")
    db_path = os.path.join(project_dir, "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    _write(os.path.join(project_dir, "profiles.yml"), profiles)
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
        "        references: ref('customer')\n"
        "    checks:\n"
        "      - name: ck_bad\n"
        "        expression: " + json.dumps("customer_id > no_such_fn(1)") + "\n"
    )
    _write(os.path.join(project_dir, "models", "shop.yml"), model)
    return project_dir


def test_ac_dtask_013_apply_failed_step(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = _make_project(tmp_path)
    monkeypatch.chdir(project_dir)

    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    captured = capsys.readouterr()
    out = captured.out

    assert rc == 1, "stdout:\n" + out + "\nstderr:\n" + captured.err

    lines = [ln.strip() for ln in out.splitlines()]
    step_index = None
    for ln in lines:
        m = re.match(r"^(\d+) error create table main\.orders$", ln)
        if m:
            step_index = m.group(1)
            break
    assert step_index is not None, "no error step line in stdout:\n" + out

    prefix = "Apply failed at step " + step_index + ": "
    pos = out.find(prefix)
    assert pos != -1, "no failure line for step " + step_index + " in:\n" + out
    line_start = out.rfind("\n", 0, pos) + 1
    assert out[line_start:pos].strip() == "", "failure line does not start with prefix"
    rest = out[pos + len(prefix):]
    assert "no_such_fn" in rest, "failure message lacks no_such_fn:\n" + out

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path)
    with open(rr_path, encoding="utf-8") as fh:
        rr = json.load(fh)
    assert field(rr, "command") == "apply"
    assert field(rr, "status") == "error"
    elapsed = field(rr, "elapsed_seconds")
    assert isinstance(elapsed, (int, float))
    assert 0 <= elapsed <= 600