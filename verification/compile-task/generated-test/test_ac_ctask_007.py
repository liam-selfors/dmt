# hotdocs-criterion: sha256:ab40c0361c12297d5d2934ef11b5ffc9cc5bf9067a33a702f63ad5bd895b0428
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

CUSTOMER_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    description: Customers\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: label\n"
    "        type: string\n"
)

ORDERS_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    description: Orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: ref('customer')\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    proj = tmp_path / "proj"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text(PROJECT_YML)
    (proj / "profiles.yml").write_text(PROFILES_YML)
    (proj / "models" / "customer.yml").write_text(CUSTOMER_YML)
    (proj / "models" / "orders.yml").write_text(ORDERS_YML)
    monkeypatch.chdir(proj)
    return str(proj)


def _common(dir_):
    return ["--project-dir", dir_, "--profiles-dir", dir_]


def test_ls_default_name_output(project, capsys):
    rc = compile_task.main(["ls"] + _common(project) + ["-s", "+orders"])
    out = capsys.readouterr().out
    assert rc == 0
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    assert lines == ["customer", "orders"]


def test_ls_json_output(project, capsys):
    rc = compile_task.main(
        ["ls"] + _common(project) + ["-s", "+orders", "--output", "json"]
    )
    out = capsys.readouterr().out
    assert rc == 0
    data = json.loads(out)
    assert isinstance(data, list)
    assert len(data) == 2
    expected_keys = {"unique_id", "name", "schema", "resource_type", "path"}
    for obj in data:
        assert isinstance(obj, dict)
        assert set(obj.keys()) == expected_keys
    by_id = {obj["unique_id"]: obj for obj in data}
    assert set(by_id) == {"entity.shop.customer", "entity.shop.orders"}
    cust = by_id["entity.shop.customer"]
    orders = by_id["entity.shop.orders"]
    assert cust["name"] == "customer"
    assert orders["name"] == "orders"
    assert cust["resource_type"] == "entity"
    assert orders["resource_type"] == "entity"
    assert cust["schema"] == "main"
    assert orders["schema"] == "main"
    assert cust["path"] == "models/customer.yml"
    assert orders["path"] == "models/orders.yml"


def test_ls_bad_selector_returns_3(project, capsys):
    rc = compile_task.main(
        ["ls"] + _common(project) + ["--select", "colour:red"]
    )
    capsys.readouterr()
    assert rc == 3