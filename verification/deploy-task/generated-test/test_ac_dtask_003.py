# hotdocs-criterion: sha256:85d1ce53852362e222c9408b8c95715d5953f17907e00d8d25a84862cd160d99
import re
from pathlib import Path

import deploy_task


MODELS_OK = (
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

MODELS_MISSING = (
    MODELS_OK
    + "      - name: missing_id\n"
    "        type: bigint\n"
    "        references: ref(\"missing_entity\")\n"
)


def _make_project(root):
    project = Path(root) / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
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
    (project / "profiles.yml").write_text(profiles)
    (project / "models" / "shop.yml").write_text(MODELS_OK)
    return project


def _create_pos(out, name):
    m = re.search(r"CREATE TABLE [^\n(]*\b" + re.escape(name) + r"\b", out)
    assert m is not None, "no CREATE TABLE for " + name + " in:\n" + out
    return m.start()


def test_ac_dtask_003_plan_writes_artifacts_and_fails_on_missing_ref(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project = _make_project(tmp_path)
    capsys.readouterr()

    rc = deploy_task.main(["plan", "--project-dir", str(project)])
    out = capsys.readouterr().out

    assert rc == 0, out
    assert (project / "target" / "plan.json").is_file()
    assert (project / "target" / "plan.sql").is_file()
    assert "CREATE TABLE" in out
    assert _create_pos(out, "customer") < _create_pos(out, "orders")
    assert "Plan: " in out
    assert "to add" in out

    (project / "models" / "shop.yml").write_text(MODELS_MISSING)
    rc2 = deploy_task.main(["plan", "--project-dir", str(project)])
    capsys.readouterr()
    assert rc2 == 1