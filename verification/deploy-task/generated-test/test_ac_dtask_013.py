# hotdocs-criterion: sha256:d3bfb26c5b82fb8dae941a54e05395c6b585c73145fb16dc634a4236f987a482
"""AC-DTASK-013: a failing CREATE TABLE makes `dmt apply` return 1 and report the failed step."""

import json
import os
import re

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def build_project(root):
    project = os.path.join(root, "shop")
    os.makedirs(project, exist_ok=True)
    write(
        os.path.join(project, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    db_path = os.path.join(root, "dev.duckdb")
    write(
        os.path.join(project, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
    )
    write(
        os.path.join(project, "models", "shop.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        references: " + repr("ref('customer')") + "\n"
        + "    checks:\n"
        + "      - name: ck_bad\n"
        + "        expression: " + repr("customer_id > no_such_fn(1)") + "\n",
    )
    return project


def label_contains(label, i):
    m = re.fullmatch(r"\[(\d+)(?:-(\d+))?\]", label)
    assert m, "unexpected label " + repr(label)
    first = int(m.group(1))
    last = int(m.group(2)) if m.group(2) else first
    return first <= i <= last


def test_ac_dtask_013_failed_create_table_reported(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    root = str(tmp_path)
    monkeypatch.chdir(root)
    project = build_project(root)

    rc = deploy_task.main(["apply", "--project-dir", project])
    captured = capsys.readouterr()

    assert rc == 1, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err

    rr_path = os.path.join(project, "target", "run_results.json")
    assert os.path.isfile(rr_path)
    with open(rr_path, encoding="utf-8") as fh:
        rr = json.load(fh)

    assert rr["command"] == "apply"
    assert rr["status"] == "error"
    elapsed = rr["elapsed_seconds"]
    assert isinstance(elapsed, (int, float))
    assert 0 <= elapsed <= 600

    failed = [
        r for r in rr["results"]
        if r["status"] == "error" and str(r["sql"]).startswith("CREATE TABLE main.orders")
    ]
    assert len(failed) == 1, rr["results"]
    i = failed[0]["index"]

    lines = [ln.rstrip("\r") for ln in (captured.out + "\n" + captured.err).splitlines()]

    change_lines = [
        ln for ln in lines
        if ln.startswith("[") and ln.endswith("] error create table main.orders")
    ]
    # The suffix starts with "] ", so the label is everything up to and including that "]".
    matching = []
    for ln in change_lines:
        label = ln[: len(ln) - len(" error create table main.orders")]
        if label_contains(label, i):
            matching.append(ln)
    assert matching, "no change line labelled with step " + str(i) + " in:\n" + "\n".join(lines)

    prefix = "Apply failed at step " + str(i) + ": "
    failed_lines = [ln for ln in lines if ln.startswith(prefix)]
    assert failed_lines, "no line starting " + repr(prefix) + " in:\n" + "\n".join(lines)
    assert any("no_such_fn" in ln[len(prefix):] for ln in failed_lines), failed_lines