# hotdocs-criterion: sha256:6fc97ef5d754f157e86f3d46616c3aa97e6918cc2f779744a05727b27f52d7c5
import json

import compile_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
)

ORDERS_YML = (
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
)


def make_project(tmp_path):
    proj = tmp_path / "proj"
    models = proj / "models"
    models.mkdir(parents=True)
    (proj / "dmt_project.yml").write_text(PROJECT_YML)
    (proj / "profiles.yml").write_text(PROFILES_YML)
    (models / "customer.yml").write_text(CUSTOMER_YML)
    (models / "orders.yml").write_text(ORDERS_YML)
    return proj


def stdout_lines(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def test_ac_ctask_007_ls_outputs_and_selector_error(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    proj = make_project(tmp_path)
    monkeypatch.chdir(proj)
    d = str(proj)
    common = ["--project-dir", d, "--profiles-dir", d]

    # 1. default name output
    capsys.readouterr()
    rc = compile_task.main(["ls"] + common + ["-s", "+orders"])
    out = capsys.readouterr().out
    assert rc == 0, out
    lines = stdout_lines(out)
    assert "customer" in lines
    assert "orders" in lines
    assert set(lines) == {"customer", "orders"}
    assert len(lines) == 2

    # 2. json output
    rc = compile_task.main(["ls"] + common + ["-s", "+orders", "--output", "json"])
    out = capsys.readouterr().out
    assert rc == 0, out
    data = json.loads(out)
    assert isinstance(data, list)
    assert len(data) == 2
    by_name = {}
    for obj in data:
        assert isinstance(obj, dict)
        for key in ("unique_id", "name", "schema", "resource_type", "path"):
            assert key in obj, (key, obj)
        by_name[obj["name"]] = obj
    assert set(by_name) == {"customer", "orders"}
    assert by_name["customer"]["unique_id"] == "entity.shop.customer"
    assert by_name["orders"]["unique_id"] == "entity.shop.orders"
    for obj in data:
        assert obj["resource_type"] == "entity"
        assert obj["schema"] == "main"
    assert by_name["customer"]["path"] == "models/customer.yml"
    assert by_name["orders"]["path"] == "models/orders.yml"

    # 3. invalid selector method -> SelectorError -> 3
    rc = compile_task.main(["ls"] + common + ["--select", "colour:red"])
    capsys.readouterr()
    assert rc == 3