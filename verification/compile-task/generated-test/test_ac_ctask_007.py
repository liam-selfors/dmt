# hotdocs-criterion: sha256:6fc97ef5d754f157e86f3d46616c3aa97e6918cc2f779744a05727b27f52d7c5
import json
import os

import pytest

import compile_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


DMT_PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)

MODEL_YML = (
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
)


@pytest.fixture
def project_dir(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    proj = tmp_path / "shop"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text(DMT_PROJECT_YML)
    (proj / "profiles.yml").write_text(PROFILES_YML)
    (proj / "models" / "shop.yml").write_text(MODEL_YML)
    monkeypatch.chdir(tmp_path)
    return str(proj)


def test_ac_ctask_007_ls_outputs_and_selector_error(project_dir, capsys):
    base = ["ls", "--project-dir", project_dir, "--profiles-dir", project_dir]

    # 1. Default (name) output: one line per selected node.
    capsys.readouterr()
    rc = compile_task.main(base + ["-s", "+orders"])
    out = capsys.readouterr().out
    assert rc == 0, out
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    assert "customer" in lines
    assert "orders" in lines
    assert sorted(lines) == ["customer", "orders"]

    # 2. JSON output: array of two objects with the documented keys.
    rc = compile_task.main(base + ["-s", "+orders", "--output", "json"])
    out = capsys.readouterr().out
    assert rc == 0, out
    data = json.loads(out)
    assert isinstance(data, list)
    assert len(data) == 2
    for obj in data:
        assert isinstance(obj, dict)
        for key in ("unique_id", "name", "schema", "resource_type", "path"):
            assert key in obj, (key, obj)
    by_name = {obj["name"]: obj for obj in data}
    assert set(by_name) == {"customer", "orders"}
    assert by_name["customer"]["unique_id"] == "entity.shop.customer"
    assert by_name["orders"]["unique_id"] == "entity.shop.orders"
    for obj in data:
        assert obj["resource_type"] == "entity"
        assert obj["path"] == "models/shop.yml"
        assert obj["schema"] == "main"

    # 3. An invalid selector method raises SelectorError -> exit code 3.
    rc = compile_task.main(base + ["--select", "colour:red"])
    capsys.readouterr()
    assert rc == 3