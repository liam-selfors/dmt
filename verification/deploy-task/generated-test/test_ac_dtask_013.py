# hotdocs-criterion: sha256:b95895e795cbce0534c4e7b6a42165b9763b78fd81c794f8af29f1f4a849be89
"""AC-DTASK-013: a failing CREATE TABLE is reported per change and in run_results.json."""

import json
import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(root):
    project_dir = os.path.join(root, "shop")
    os.makedirs(project_dir)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    db_path = os.path.join(root, "shop.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    _write(
        os.path.join(project_dir, "models", "shop.yml"),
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
    return project_dir


def _label_contains(label, index):
    inner = label.strip()
    assert inner.startswith("[") and inner.endswith("]"), label
    inner = inner[1:-1]
    if "-" in inner:
        first, last = inner.split("-", 1)
        return int(first) <= index <= int(last)
    return int(inner) == index


def test_ac_dtask_013_failed_create_table_reported(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)
    project_dir = _build_project(str(tmp_path))

    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    captured = capsys.readouterr()

    assert rc == 1, captured.out + captured.err

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path), captured.out + captured.err
    with open(rr_path, encoding="utf-8") as fh:
        rr = json.load(fh)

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
    i = field(failing[0], "index")
    assert isinstance(i, int)

    lines = [ln.rstrip() for ln in (captured.out + "\n" + captured.err).splitlines()]

    change_lines = [
        ln for ln in lines
        if ln.startswith("[") and ln.endswith("] error create table main.orders")
    ]
    assert change_lines, captured.out + captured.err
    assert any(
        _label_contains(ln[: ln.index("]") + 1], i) for ln in change_lines
    ), (i, change_lines)

    prefix = "Apply failed at step " + str(i) + ": "
    failed_lines = [ln for ln in lines if ln.startswith(prefix)]
    assert failed_lines, (prefix, captured.out + captured.err)
    assert any("no_such_fn" in ln[len(prefix):] for ln in failed_lines), failed_lines