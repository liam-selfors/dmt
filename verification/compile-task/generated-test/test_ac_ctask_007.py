# hotdocs-criterion: sha256:26586095bafe9f58acb0b1bf13cb4e5c91bc8756466579e0a9333d24d22bc31d
import json
from pathlib import Path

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

MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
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


def make_project(tmp_path):
    proj = tmp_path / "proj"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text(PROJECT_YML)
    (proj / "profiles.yml").write_text(PROFILES_YML)
    (proj / "models" / "shop.yml").write_text(MODEL_YML)
    return proj


def common(proj):
    return [
        "--project-dir", str(proj),
        "--profiles-dir", str(proj),
        "--target", "dev",
    ]


def test_ac_ctask_007_ls_outputs_and_selector_error(tmp_path, capsys, monkeypatch):
    proj = make_project(tmp_path)
    monkeypatch.chdir(tmp_path)

    # 1. default name output
    capsys.readouterr()
    rc = compile_task.main(["ls"] + common(proj) + ["-s", "+orders"])
    out = capsys.readouterr().out
    assert rc == 0
    lines = [l.strip() for l in out.splitlines() if l.strip()]
    assert lines == ["customer", "orders"]

    # 2. JSON output
    rc = compile_task.main(
        ["ls"] + common(proj) + ["-s", "+orders", "--output", "json"]
    )
    out = capsys.readouterr().out
    assert rc == 0
    data = json.loads(out)
    assert isinstance(data, list)
    assert len(data) == 2
    for obj in data:
        assert isinstance(obj, dict)
        for key in ("unique_id", "name", "schema", "resource_type", "path"):
            assert key in obj
    by_id = {o["unique_id"]: o for o in data}
    assert set(by_id) == {"entity.shop.customer", "entity.shop.orders"}
    assert by_id["entity.shop.customer"]["name"] == "customer"
    assert by_id["entity.shop.orders"]["name"] == "orders"
    for o in data:
        assert o["resource_type"] == "entity"
        assert o["schema"] == "main"
        assert o["path"] == "models/shop.yml"

    # 3. invalid selector method -> SelectorError -> 3
    rc = compile_task.main(["ls"] + common(proj) + ["--select", "colour:red"])
    capsys.readouterr()
    assert rc == 3