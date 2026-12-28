# hotdocs-criterion: sha256:cf2aabec7fd39c1c61cabe8c6403a879def18bc32fae0ca9d4abe054bcabc0b8
"""AC-DTASK-003 (covers R-DTASK-004): `dmt plan` compiles, plans and prints.

Given a minimal project "shop" with a duckdb file target and entities
customer and orders (orders references customer), main(["plan",
"--project-dir", dir]) returns 0, prints nothing to stderr, writes
target/plan.json and target/plan.sql, and prints CREATE TABLE for customer
before orders and a "Plan: ... to add" line; with a reference to
ref("missing_entity") added it returns 1.
"""

import os
import re

import pytest

import deploy_task


ORDERS_AND_CUSTOMER = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: ref('customer')\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: name\n"
    "        type: string\n"
)

MISSING_REF_COLUMN = (
    "      - name: missing_id\n"
    "        type: bigint\n"
    "        references: ref(\"missing_entity\")\n"
)


def _yaml_quote(value):
    # Single-quoted YAML scalar; a single quote is doubled.
    return "'" + value.replace("'", "''") + "'"


def _make_project(root, models_text):
    root.mkdir(parents=True, exist_ok=True)
    (root / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(root / "dev.duckdb")
    (root / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + _yaml_quote(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    models = root / "models"
    models.mkdir()
    (models / "shop.yml").write_text(models_text, encoding="utf-8")
    return root


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_plan_succeeds_and_prints_plan(clean_env, capsys):
    project = _make_project(clean_env / "shop", ORDERS_AND_CUSTOMER)
    capsys.readouterr()

    code = deploy_task.main(
        ["plan", "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    out, err = capsys.readouterr()

    assert code == 0, "stdout:\n" + out + "\nstderr:\n" + err
    assert err == "", "expected empty stderr, got:\n" + err

    target_dir = project / "target"
    assert (target_dir / "plan.json").is_file()
    assert (target_dir / "plan.sql").is_file()

    customer = re.search(r"CREATE TABLE [^\n(]*\bcustomer\b", out)
    orders = re.search(r"CREATE TABLE [^\n(]*\borders\b", out)
    assert customer is not None, "no CREATE TABLE for customer in:\n" + out
    assert orders is not None, "no CREATE TABLE for orders in:\n" + out
    assert customer.start() < orders.start(), (
        "customer must be created before orders:\n" + out
    )

    assert "Plan: " in out
    plan_lines = [line for line in out.splitlines() if line.startswith("Plan: ")]
    assert plan_lines, "no 'Plan: ' line in:\n" + out
    assert "to add" in plan_lines[-1]


def test_plan_with_missing_reference_returns_1(clean_env, capsys):
    project = _make_project(
        clean_env / "shop_missing", ORDERS_AND_CUSTOMER + MISSING_REF_COLUMN
    )
    capsys.readouterr()

    code = deploy_task.main(
        ["plan", "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    out, err = capsys.readouterr()

    assert code == 1, "stdout:\n" + out + "\nstderr:\n" + err
    assert not os.path.exists(os.path.join(str(project), "target", "plan.json"))