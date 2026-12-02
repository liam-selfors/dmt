# hotdocs-criterion: sha256:7d191195edede118689743cfccb19ed522685b13e38d083468a882754398b364
import os
import re

import deploy_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


MODEL_OK = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_name\n"
    "        type: string\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: ref('customer')\n"
)

MODEL_MISSING = MODEL_OK + (
    "      - name: other_id\n"
    "        type: bigint\n"
    "        references: ref(\"missing_entity\")\n"
)


def _make_project(root):
    project_dir = str(root / "shop")
    _write(os.path.join(project_dir, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    _write(os.path.join(project_dir, "models", "shop.yml"), MODEL_OK)
    return project_dir


def _first_create_index(out, name):
    m = re.search(r"CREATE TABLE\s+\S*\b" + re.escape(name) + r"\b", out)
    return m.start() if m else -1


def test_plan_writes_artifacts_and_orders_creates(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = _make_project(tmp_path)

    rc = deploy_task.main(["plan", "--project-dir", project_dir])
    captured = capsys.readouterr()
    out = captured.out

    assert rc == 0, out + captured.err
    assert os.path.isfile(os.path.join(project_dir, "target", "plan.json"))
    assert os.path.isfile(os.path.join(project_dir, "target", "plan.sql"))

    assert "CREATE TABLE" in out
    i_customer = _first_create_index(out, "customer")
    i_orders = _first_create_index(out, "orders")
    assert i_customer >= 0, out
    assert i_orders >= 0, out
    assert i_customer < i_orders, out

    assert "Plan: " in out
    assert "to add" in out


def test_plan_with_missing_ref_returns_1(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = _make_project(tmp_path)

    rc = deploy_task.main(["plan", "--project-dir", project_dir])
    captured = capsys.readouterr()
    assert rc == 0, captured.out + captured.err

    _write(os.path.join(project_dir, "models", "shop.yml"), MODEL_MISSING)
    rc2 = deploy_task.main(["plan", "--project-dir", project_dir])
    capsys.readouterr()
    assert rc2 == 1