# hotdocs-criterion: sha256:98b8f9c6c7de0a7d4f9eba763844f82e9a191d6cbb148345a64242fd45e73077
import json
import re
from pathlib import Path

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
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_name\n"
    "        type: string\n"
)

ORDERS_HEAD = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
)

ORDERS_YML = ORDERS_HEAD

ORDERS_BROKEN_YML = (
    ORDERS_HEAD
    + "      - name: missing_id\n"
    + "        type: bigint\n"
    + "        references: 'ref(\"missing_entity\")'\n"
)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_project(root):
    _write(root / "dmt_project.yml", PROJECT_YML)
    _write(root / "profiles.yml", PROFILES_YML)
    _write(root / "models" / "customer.yml", CUSTOMER_YML)
    _write(root / "models" / "orders.yml", ORDERS_YML)


def test_ac_ctask_006_compile_writes_manifest_then_fails_on_missing_ref(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    project = tmp_path / "shop"
    _build_project(project)
    monkeypatch.chdir(tmp_path)

    argv = [
        "compile",
        "--project-dir",
        str(project),
        "--profiles-dir",
        str(project),
    ]

    # First run: valid project.
    capsys.readouterr()
    rc = compile_task.main(list(argv))
    captured = capsys.readouterr()
    output = captured.out + captured.err

    assert rc == 0, output
    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file(), output
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert "entity.shop.customer" in data["nodes"]
    assert "entity.shop.orders" in data["nodes"]
    assert re.search(
        r"Compiled 2 entities, 0 sources, 1 relationship(?!s)", output
    ), output

    # Second run: add a reference to a missing entity.
    manifest_path.unlink()
    _write(project / "models" / "orders.yml", ORDERS_BROKEN_YML)

    rc2 = compile_task.main(list(argv))
    captured2 = capsys.readouterr()
    output2 = captured2.out + captured2.err

    assert rc2 == 1, output2
    assert any("missing_entity" in line for line in output2.splitlines()), output2
    assert not manifest_path.exists(), output2
    assert "Compiled " not in output2