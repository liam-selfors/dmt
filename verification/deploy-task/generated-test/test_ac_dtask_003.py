# hotdocs-criterion: sha256:6e5e19b99c4b178989d3e02a9e5a9bd29b6a56e44ba50c90f3b9c23e1a3944ac
import re
from pathlib import Path

import deploy_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

MODEL_OK = (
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
)

MODEL_BROKEN = MODEL_OK + (
    "      - name: missing_id\n"
    "        type: bigint\n"
    "        references: ref('missing_entity')\n"
)


def _write_project(root, model_text):
    project = root / "shop"
    (project / "models").mkdir(parents=True, exist_ok=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "models" / "shop.yml").write_text(model_text)
    db_path = str(root / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles)
    return project


def _created_tables(stdout):
    names = []
    for match in re.finditer(r"CREATE TABLE\s+(\S+)", stdout):
        rel = match.group(1).rstrip("(").strip()
        last = rel.split(".")[-1].strip('"`[]').lower()
        names.append(last)
    return names


def test_ac_dtask_003_plan_minimal_project(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project = _write_project(tmp_path, MODEL_OK)
    argv = ["plan", "--project-dir", str(project), "--profiles-dir", str(project)]

    capsys.readouterr()
    rc = deploy_task.main(argv)
    captured = capsys.readouterr()

    assert rc == 0, captured.out + captured.err
    assert captured.err == ""

    target_dir = project / "target"
    assert (target_dir / "plan.json").is_file()
    assert (target_dir / "plan.sql").is_file()

    out = captured.out
    assert "CREATE TABLE" in out
    tables = _created_tables(out)
    assert "customer" in tables, out
    assert "orders" in tables, out
    assert tables.index("customer") < tables.index("orders"), out
    assert "Plan: " in out
    assert "to add" in out


def test_ac_dtask_003_plan_missing_ref_returns_1(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project = _write_project(tmp_path, MODEL_OK)
    argv = ["plan", "--project-dir", str(project), "--profiles-dir", str(project)]

    rc = deploy_task.main(argv)
    capsys.readouterr()
    assert rc == 0

    (project / "models" / "shop.yml").write_text(MODEL_BROKEN)
    rc = deploy_task.main(argv)
    capsys.readouterr()
    assert rc == 1