# hotdocs-criterion: sha256:9702ad50ff57398e323610507ac7c1f3abb1a9d43156c3f4890d5a06ba4818b5
import json
import re

import pytest

import deploy_task


pytest.importorskip("duckdb")


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_project(root):
    project = root / "shop"
    project.mkdir()
    write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    db_path = str(root / "dev.duckdb")
    write(
        project / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    write(
        project / "models" / "shop.yml",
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
        "        expression: " + json.dumps("customer_id > no_such_fn(1)") + "\n",
    )
    return project


def test_ac_dtask_013_apply_failing_step_reports_error(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = build_project(tmp_path)
    monkeypatch.chdir(tmp_path)

    rc = deploy_task.main(["apply", "--project-dir", str(project)])

    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err

    assert rc == 1, output

    lines = output.splitlines()
    step_indices = []
    for line in lines:
        m = re.match(r"^\s*(\d+) error create table main\.orders\s*$", line)
        if m:
            step_indices.append(int(m.group(1)))
    assert step_indices, "no '<i> error create table main.orders' line in:\n" + output
    i = step_indices[0]

    prefix = "Apply failed at step " + str(i) + ": "
    pos = None
    for idx, line in enumerate(lines):
        if line.startswith(prefix):
            pos = idx
            break
    assert pos is not None, "no line starting " + repr(prefix) + " in:\n" + output
    first = lines[pos][len(prefix):]
    remainder = "\n".join([first] + lines[pos + 1:])
    assert "no_such_fn" in remainder, output

    rr_path = project / "target" / "run_results.json"
    assert rr_path.is_file(), "run_results.json not written"
    rr = json.loads(rr_path.read_text(encoding="utf-8"))
    assert rr["command"] == "apply"
    assert rr["status"] == "error"
    elapsed = rr["elapsed_seconds"]
    assert isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool)
    assert 0 <= elapsed <= 600