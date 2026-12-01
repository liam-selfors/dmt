# hotdocs-criterion: sha256:221c5c88934b29c2abb6e699da23a352443fa3ac0d435f45ea3ec279c3e66309
"""AC-DTASK-003: `dmt plan` compiles, plans, writes plan.json/plan.sql and
prints the SQL followed by the plan summary; an unresolved reference makes
it return 1."""

import re
from pathlib import Path

import pytest

import deploy_task


ORDERS_FIRST_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: ref('customer')\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_name\n"
    "        type: string\n"
)

MISSING_REF_COLUMN = (
    "      - name: missing_id\n"
    "        type: bigint\n"
    "        references: ref('missing_entity')\n"
)


def _write_project(project_dir, model_text):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "shop.yml").write_text(model_text, encoding="utf-8")


def _create_table_index(text, name):
    pattern = re.compile(
        r"CREATE TABLE\s+[^\s(]*\b" + re.escape(name) + r"\b", re.IGNORECASE
    )
    match = pattern.search(text)
    return match.start() if match else -1


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)


def test_plan_writes_artifacts_and_prints_ordered_sql(tmp_path, capsys):
    pytest.importorskip("duckdb")
    project_dir = tmp_path / "shop"
    _write_project(project_dir, ORDERS_FIRST_MODEL)

    rc = deploy_task.main(["plan", "--project-dir", str(project_dir)])
    out = capsys.readouterr().out

    assert rc == 0, out
    assert (project_dir / "target" / "plan.json").is_file()
    assert (project_dir / "target" / "plan.sql").is_file()

    assert "CREATE TABLE" in out
    customer_at = _create_table_index(out, "customer")
    orders_at = _create_table_index(out, "orders")
    assert customer_at >= 0, out
    assert orders_at >= 0, out
    assert customer_at < orders_at, out

    assert "Plan: " in out
    assert "to add" in out
    assert out.index("Plan: ") > orders_at


def test_plan_with_unresolved_reference_returns_1(tmp_path, capsys):
    pytest.importorskip("duckdb")
    project_dir = tmp_path / "shop"
    _write_project(project_dir, ORDERS_FIRST_MODEL)

    rc = deploy_task.main(["plan", "--project-dir", str(project_dir)])
    capsys.readouterr()
    assert rc == 0

    broken = ORDERS_FIRST_MODEL.replace(
        "        references: ref('customer')\n",
        "        references: ref('customer')\n" + MISSING_REF_COLUMN,
        1,
    )
    assert "missing_entity" in broken
    (project_dir / "models" / "shop.yml").write_text(broken, encoding="utf-8")

    rc = deploy_task.main(["plan", "--project-dir", str(project_dir)])
    captured = capsys.readouterr()
    assert rc == 1, captured.out + captured.err