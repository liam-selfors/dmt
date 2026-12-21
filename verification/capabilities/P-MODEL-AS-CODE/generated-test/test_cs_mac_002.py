# hotdocs-criterion: sha256:b983bf45ee3b88b61a9b1422933668c3e7f8371a90771f0407b0af164f084396
import os
import re

import compile_task


MODEL_TEXT = (
    "version: 1\n"                                   # line 1
    "entities:\n"                                    # line 2
    "  - name: orders\n"                             # line 3
    "    columns:\n"                                 # line 4
    "      - name: id\n"                             # line 5
    "        type: bigint\n"                         # line 6
    "        primary_key: true\n"                    # line 7
    "      - name: customer_id\n"                    # line 8
    "        type: bigint\n"                         # line 9
    "        references: \"ref('missing_entity')\"\n"  # line 10
)

PROJECT_TEXT = "name: shop\nconfig-version: 1\n"

PROFILES_TEXT = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      path: dev.duckdb\n"
    "      schema: main\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_cs_mac_002_unresolved_ref_fails_compile(tmp_path, monkeypatch, capsys, caplog):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write(str(project_dir / "dmt_project.yml"), PROJECT_TEXT)
    _write(str(project_dir / "profiles.yml"), PROFILES_TEXT)
    _write(str(project_dir / "models" / "orders.yml"), MODEL_TEXT)

    monkeypatch.chdir(str(project_dir))

    rc = compile_task.main(
        [
            "compile",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )

    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err + "\n" + caplog.text

    # exits 1
    assert rc == 1, "expected exit code 1, got " + repr(rc) + "; output: " + output

    # writes no manifest
    assert not (project_dir / "target" / "manifest.json").exists()

    # the error names the model file, its line, and "missing_entity"
    assert "missing_entity" in output, output
    lines_with_name = [ln for ln in output.splitlines() if "missing_entity" in ln]
    assert lines_with_name, output

    pattern = re.compile(r"models/orders\.yml\D{0,3}(\d+)")
    found = False
    for ln in lines_with_name:
        for m in pattern.finditer(ln):
            if int(m.group(1)) in (8, 10):
                found = True
    assert found, (
        "expected an error line naming models/orders.yml with the reference's line "
        "and 'missing_entity'; output: " + output
    )