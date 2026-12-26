# hotdocs-criterion: sha256:d2b6ab2a11e0187cb225e65b2a9f98353f9ba15fae9fcbf93a76bf89a3d11840
"""CS-MAC-002: compiling a project whose entity references ref('missing_entity')
exits 1, writes no manifest, and the error names the model file, its line and
"missing_entity"."""

import os
import re

import compile_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

# The column with the bad reference is written as a one-line flow mapping on
# line 9, so the column item and its `references` value start on the same line.
MODEL_YML = (
    "version: 1\n"                                                       # 1
    "entities:\n"                                                        # 2
    "  - name: orders\n"                                                 # 3
    "    columns:\n"                                                     # 4
    "      - name: id\n"                                                 # 5
    "        type: bigint\n"                                             # 6
    "        primary_key: true\n"                                        # 7
    "      - name: amount\n"                                             # 8
    "      - {name: customer_id, type: bigint, references: \"ref('missing_entity')\"}\n"  # 9
)
BAD_LINE = 9


def _fix_model():
    # Line 8 above must be a complete column; give it a type on the same line.
    return MODEL_YML.replace(
        "      - name: amount\n",
        "      - {name: amount, type: integer}\n",
    )


def _profiles_yml(project_dir):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(os.path.join(project_dir, "shop.duckdb")) + "\n"
        "      schema: main\n"
    )


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _run(argv):
    try:
        return compile_task.main(argv)
    except SystemExit as exc:  # tolerate an implementation that exits
        code = exc.code
        return 0 if code is None else code


def test_cs_mac_002_unresolved_ref_fails_compile(tmp_path, monkeypatch, capfd):
    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    _write(os.path.join(project_dir, "dmt_project.yml"), PROJECT_YML)
    _write(os.path.join(project_dir, "profiles.yml"), _profiles_yml(project_dir))
    model_text = _fix_model()
    _write(os.path.join(project_dir, "models", "orders.yml"), model_text)

    # Sanity: the bad reference sits on the expected line.
    assert "missing_entity" in model_text.splitlines()[BAD_LINE - 1]

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(project_dir)

    manifest_path = os.path.join(project_dir, "target", "manifest.json")
    assert not os.path.exists(manifest_path)

    code = _run([
        "compile",
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ])
    captured = capfd.readouterr()
    output = captured.out + captured.err

    assert code == 1, "expected exit 1, got " + repr(code) + "\n" + output
    assert not os.path.exists(manifest_path), "a manifest was written"

    assert "missing_entity" in output, output
    assert "orders.yml" in output, output

    # The error names the model file together with the line of the reference.
    matches = re.findall(r"orders\.yml:(\d+)", output)
    assert matches, "no <file>:<line> in the error output:\n" + output
    assert str(BAD_LINE) in matches, (
        "the error does not name line " + repr(BAD_LINE) + ":\n" + output
    )
    # The line naming the file and line is the one naming missing_entity.
    error_lines = [
        ln for ln in output.splitlines()
        if "orders.yml:" + str(BAD_LINE) in ln and "missing_entity" in ln
    ]
    assert error_lines, output