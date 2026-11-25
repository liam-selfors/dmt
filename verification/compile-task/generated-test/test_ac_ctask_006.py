# hotdocs-criterion: sha256:481f8134d65b646d4741f1c5ca7727dda6928c12d46f9ed08fd2dc544762f94d
import json
import os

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
    "      - name: name\n"
    "        type: string\n"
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

ORDERS_BROKEN_YML = ORDERS_YML + (
    "      - name: missing_id\n"
    "        type: bigint\n"
    "        references: ref('missing_entity')\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _all_lines(captured):
    return (captured.out + "\n" + captured.err).splitlines()


def test_compile_writes_manifest_then_fails_on_missing_ref(tmp_path, capsys, monkeypatch):
    for name in ("DMT_PROFILES_DIR", "DMT_TARGET"):
        monkeypatch.delenv(name, raising=False)

    project = tmp_path / "shop"
    project.mkdir()
    proj_dir = str(project)
    _write(os.path.join(proj_dir, "dmt_project.yml"), PROJECT_YML)
    _write(os.path.join(proj_dir, "profiles.yml"), PROFILES_YML)
    _write(os.path.join(proj_dir, "models", "customer.yml"), CUSTOMER_YML)
    _write(os.path.join(proj_dir, "models", "orders.yml"), ORDERS_YML)

    manifest_path = os.path.join(proj_dir, "target", "manifest.json")

    capsys.readouterr()
    rc = compile_task.main(["compile", "--project-dir", proj_dir])
    captured = capsys.readouterr()

    assert rc == 0, captured.out + captured.err
    assert os.path.isfile(manifest_path)
    with open(manifest_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    assert isinstance(data, dict)
    lines = _all_lines(captured)
    assert any(
        "Compiled 2 entities, 0 sources, 1 relationships" in line for line in lines
    ), captured.out + captured.err

    # Remove the first manifest so any newly written one would be detected.
    os.remove(manifest_path)
    assert not os.path.exists(manifest_path)

    _write(os.path.join(proj_dir, "models", "orders.yml"), ORDERS_BROKEN_YML)

    rc2 = compile_task.main(["compile", "--project-dir", proj_dir])
    captured2 = capsys.readouterr()

    assert rc2 == 1, captured2.out + captured2.err
    lines2 = _all_lines(captured2)
    assert any("missing_entity" in line for line in lines2), captured2.out + captured2.err
    assert not os.path.exists(manifest_path)
    assert not any(
        line.startswith("Compiled ") for line in lines2
    ), captured2.out + captured2.err