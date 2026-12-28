# hotdocs-criterion: sha256:e60d0974bf69923078d5e365d7b665e1b0f5eb752f6a03cbbece480a91260bd3
"""CS-MAC-002: an unresolved ref('missing_entity') makes "dmt compile"
exit 1, write no manifest, and report the model file, its line and
"missing_entity"."""

import os
import re

import compile_task


MODEL_TEXT = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - {name: id, type: bigint, primary_key: true}\n"
    "      - {name: customer_id, type: bigint, references: \"ref('missing_entity')\"}\n"
)
# The column with the bad reference, and its references value, are on line 6.
REF_LINE = 6


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(root):
    _write(
        os.path.join(root, "dmt_project.yml"),
        "name: shop\n" "config-version: 1\n",
    )
    _write(
        os.path.join(root, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(os.path.join(root, "dev.duckdb")) + "\n"
        "      schema: main\n",
    )
    _write(os.path.join(root, "models", "orders.yml"), MODEL_TEXT)


def _run(argv):
    try:
        code = compile_task.main(argv)
    except SystemExit as exc:  # tolerate a main that exits instead of returning
        code = exc.code
    return code


def test_cs_mac_002_unresolved_ref_fails_compile(tmp_path, monkeypatch, capfd):
    project = tmp_path / "proj"
    project.mkdir()
    root = str(project)
    _build_project(root)

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(root)

    manifest_path = project / "target" / "manifest.json"
    assert not manifest_path.exists()

    code = _run(["compile", "--project-dir", root, "--profiles-dir", root])
    captured = capfd.readouterr()
    output = captured.out + "\n" + captured.err

    assert code == 1, "expected exit 1, got " + repr(code) + "; output:\n" + output

    assert not manifest_path.exists(), "compile wrote a manifest despite the error"

    assert "missing_entity" in output, output

    # The error names the model file and the line of the reference.
    matches = re.findall(r"orders\.yml:(\d+)", output)
    assert matches, "no '<model file>:<line>' in output:\n" + output
    assert any(int(m) == REF_LINE for m in matches), (
        "expected line " + repr(REF_LINE) + " in output:\n" + output
    )

    # The line that names the file and line also names missing_entity.
    error_lines = [
        ln for ln in output.splitlines()
        if "orders.yml:" + str(REF_LINE) in ln and "missing_entity" in ln
    ]
    assert error_lines, (
        "no single error line names the file, line and missing_entity:\n" + output
    )
    assert any("models/orders.yml" in ln for ln in error_lines), output