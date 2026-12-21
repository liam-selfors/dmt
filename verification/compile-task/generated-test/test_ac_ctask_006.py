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

MODELS_YML = (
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

MISSING_REF_COLUMN = (
    "      - name: missing_id\n"
    "        type: bigint\n"
    "        references: ref('missing_entity')\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_ac_ctask_006_compile_writes_manifest_then_fails_on_missing_ref(tmp_path, monkeypatch, capfd):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    monkeypatch.chdir(str(project_dir))

    _write(str(project_dir / "dmt_project.yml"), PROJECT_YML)
    _write(str(project_dir / "profiles.yml"), PROFILES_YML)
    models_path = str(project_dir / "models" / "shop.yml")
    _write(models_path, MODELS_YML)

    manifest_path = project_dir / "target" / "manifest.json"

    # First run: success
    rc = compile_task.main(["compile", "--project-dir", str(project_dir)])
    out, err = capfd.readouterr()
    combined = out + err
    assert rc == 0, combined
    assert manifest_path.is_file(), combined
    assert "Compiled 2 entities, 0 sources, 1 relationships" in combined, combined

    # Remove the first manifest so any write by the second run is detectable
    os.remove(str(manifest_path))
    assert not manifest_path.exists()

    # Second run: add a reference to a missing entity
    _write(models_path, MODELS_YML + MISSING_REF_COLUMN)

    rc2 = compile_task.main(["compile", "--project-dir", str(project_dir)])
    out2, err2 = capfd.readouterr()
    combined2 = out2 + err2
    assert rc2 == 1, combined2
    lines = combined2.splitlines()
    assert any("missing_entity" in line for line in lines), combined2
    assert not manifest_path.exists(), combined2
    assert "Compiled " not in combined2, combined2