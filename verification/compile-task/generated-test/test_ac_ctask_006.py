# hotdocs-criterion: sha256:78a91390e98706f9a5ccce6c91024e3678e0e58b0c6125bf133ba7d5b51182c6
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
    "  - name: customer\n"
    "    description: Customers\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_name\n"
    "        type: string\n"
)

ORDERS_BASE_YML = (
    "  - name: orders\n"
    "    description: Orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('customer')\"\n"
)

MISSING_REF_COLUMN_YML = (
    "      - name: missing_id\n"
    "        type: bigint\n"
    "        references: \"ref('missing_entity')\"\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _models_text(with_missing):
    text = "version: 1\nentities:\n" + CUSTOMER_YML + ORDERS_BASE_YML
    if with_missing:
        text = text + MISSING_REF_COLUMN_YML
    return text


def test_ac_ctask_006_compile_writes_manifest_then_fails_on_missing_ref(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    _write(os.path.join(project_dir, "dmt_project.yml"), PROJECT_YML)
    _write(os.path.join(project_dir, "profiles.yml"), PROFILES_YML)
    model_path = os.path.join(project_dir, "models", "shop.yml")
    _write(model_path, _models_text(False))

    manifest_path = os.path.join(project_dir, "target", "manifest.json")

    # First run: succeeds
    capsys.readouterr()
    rc1 = compile_task.main(["compile", "--project-dir", project_dir])
    out1 = capsys.readouterr()
    combined1 = out1.out + out1.err

    assert rc1 == 0, combined1
    assert os.path.isfile(manifest_path)
    assert "Compiled 2 entities, 0 sources, 1 relationships" in combined1

    # Remove the first manifest so any newly written one is detectable
    os.remove(manifest_path)
    assert not os.path.exists(manifest_path)

    # Second run: add an unresolved reference
    _write(model_path, _models_text(True))
    rc2 = compile_task.main(["compile", "--project-dir", project_dir])
    out2 = capsys.readouterr()
    combined2 = out2.out + out2.err

    assert rc2 == 1, combined2
    assert any("missing_entity" in line for line in combined2.splitlines()), combined2
    assert not os.path.exists(manifest_path)
    assert "Compiled 2 entities" not in combined2