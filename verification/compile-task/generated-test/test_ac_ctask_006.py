# hotdocs-criterion: sha256:38bd4403b0e2386f39dc629a1cdf60b85126d4237b17b7714348046fcfb12451
import os

import compile_task


SUMMARY = "Compiled 2 entities, 0 sources, 1 relationships"


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _project_yml():
    return "name: shop\nconfig-version: 1\n"


def _profiles_yml():
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n"
    )


def _models_yml(with_missing):
    text = (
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
        "        references: ref('customer')\n"
    )
    if with_missing:
        text += (
            "      - name: missing_id\n"
            "        type: bigint\n"
            "        references: ref('missing_entity')\n"
        )
    return text


def test_ac_ctask_006_compile_writes_manifest_then_fails_on_missing_ref(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    proj = str(project_dir)
    _write(os.path.join(proj, "dmt_project.yml"), _project_yml())
    _write(os.path.join(proj, "profiles.yml"), _profiles_yml())
    model_path = os.path.join(proj, "models", "shop.yml")
    _write(model_path, _models_yml(False))

    manifest_path = os.path.join(proj, "target", "manifest.json")

    # First run: valid project.
    capsys.readouterr()
    rc1 = compile_task.main(["compile", "--project-dir", proj])
    cap1 = capsys.readouterr()
    out1 = cap1.out + cap1.err
    assert rc1 == 0, out1
    assert os.path.isfile(manifest_path)
    assert os.path.getsize(manifest_path) > 0
    assert SUMMARY in out1, out1

    # Remove the first manifest so any new write is detectable.
    os.remove(manifest_path)
    assert not os.path.exists(manifest_path)

    # Second run: add a reference to a missing entity.
    _write(model_path, _models_yml(True))
    rc2 = compile_task.main(["compile", "--project-dir", proj])
    cap2 = capsys.readouterr()
    out2 = cap2.out + cap2.err
    assert rc2 == 1, out2
    assert any("missing_entity" in line for line in out2.splitlines()), out2
    assert SUMMARY not in out2
    assert not os.path.exists(manifest_path)