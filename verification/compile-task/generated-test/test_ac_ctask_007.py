# hotdocs-criterion: sha256:4aaa554ae4e6c0de9f86c2755e3e34381f32583083b66178d01cdcfc15e9f620
import json

import pytest

import compile_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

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
    "      - name: full_label\n"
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def project(tmp_path, monkeypatch):
    proj = tmp_path / "proj"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text(PROJECT_YML)
    (proj / "profiles.yml").write_text(PROFILES_YML)
    (proj / "models" / "shop.yml").write_text(MODEL_YML)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    return str(proj)


def _common(d):
    return ["--project-dir", d, "--profiles-dir", d]


def test_ls_name_output_selects_orders_and_parent(project, capsys):
    rc = compile_task.main(["ls"] + _common(project) + ["-s", "+orders"])
    out = capsys.readouterr().out
    assert rc == 0, out
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    assert sorted(lines) == ["customer", "orders"]


def test_ls_json_output(project, capsys):
    rc = compile_task.main(
        ["ls"] + _common(project) + ["-s", "+orders", "--output", "json"]
    )
    out = capsys.readouterr().out
    assert rc == 0, out
    data = json.loads(out)
    assert isinstance(data, list)
    assert len(data) == 2
    by_name = {}
    for obj in data:
        assert isinstance(obj, dict)
        assert set(obj.keys()) == {
            "unique_id", "name", "schema", "resource_type", "path"
        }
        by_name[obj["name"]] = obj
    assert set(by_name) == {"customer", "orders"}
    assert by_name["customer"]["unique_id"] == "entity.shop.customer"
    assert by_name["orders"]["unique_id"] == "entity.shop.orders"
    for obj in data:
        assert obj["resource_type"] == "entity"
        assert obj["schema"] == "main"
        assert obj["path"] == "models/shop.yml"


def test_ls_bad_selector_returns_3(project, capsys):
    rc = compile_task.main(
        ["ls"] + _common(project) + ["--select", "colour:red"]
    )
    capsys.readouterr()
    assert rc == 3