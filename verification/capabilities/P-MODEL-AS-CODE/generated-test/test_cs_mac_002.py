# hotdocs-criterion: sha256:6b42d60604e0913188c4cad50bc60118d0b753b876ee1d3c73c7aa85782b4f07
"""CS-MAC-002: a ref to a missing entity fails compile with a located error.

Given a project in which an entity references ref('missing_entity')
When "dmt compile" runs
Then it exits 1, writes no manifest, and the error names the model file,
  its line, and "missing_entity"
"""

import os
import re

import compile_task


MODEL_TEXT = (
    "version: 1\n"                                   # 1
    "entities:\n"                                    # 2
    "  - name: orders\n"                             # 3
    "    columns:\n"                                 # 4
    "      - name: id\n"                             # 5
    "        type: bigint\n"                         # 6
    "        primary_key: true\n"                    # 7
    "      - name: customer_id\n"                    # 8
    "        type: bigint\n"                         # 9
    "        references: \"ref('missing_entity')\"\n"  # 10
)

ENTITY_LINE = 3
COLUMN_LINE = 8
REFERENCES_LINE = 10


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root):
    _write(
        os.path.join(root, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    _write(
        os.path.join(root, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(os.path.join(root, "shop.duckdb")) + "\n"
        + "      schema: main\n",
    )
    _write(os.path.join(root, "models", "orders.yml"), MODEL_TEXT)


def _run(argv):
    try:
        return compile_task.main(argv)
    except SystemExit as exc:  # tolerate an argparse-style exit
        code = exc.code
        return code if isinstance(code, int) else 1


def test_compile_fails_on_unresolved_ref(tmp_path, monkeypatch, capsys):
    root = str(tmp_path / "proj")
    os.makedirs(root)
    _make_project(root)

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.setenv("DMT_PROFILES_DIR", root)
    monkeypatch.chdir(root)

    code = _run(
        [
            "compile",
            "--project-dir", root,
            "--profiles-dir", root,
            "--log-format", "text",
        ]
    )
    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err

    # Exits 1: the command ran and found a compile error.
    assert code == 1, "expected exit 1, got " + repr(code) + "; output:\n" + output

    # Writes no manifest.
    assert not os.path.exists(os.path.join(root, "target", "manifest.json")), (
        "a manifest was written despite the compile error"
    )

    # The error names "missing_entity".
    assert "missing_entity" in output, "error does not name missing_entity:\n" + output

    # The error names the model file and its line.
    assert "models/orders.yml" in output, "error does not name the model file:\n" + output
    lines = [int(m) for m in re.findall(r"models/orders\.yml:(\d+)", output)]
    assert lines, "error does not give a line for the model file:\n" + output
    plausible = {ENTITY_LINE, COLUMN_LINE, REFERENCES_LINE}
    assert any(n in plausible for n in lines), (
        "error line " + repr(lines) + " does not point at the reference; output:\n" + output
    )

    # The located line and the missing name appear in the same error line.
    located = [
        ln for ln in output.splitlines()
        if re.search(r"models/orders\.yml:\d+", ln) and "missing_entity" in ln
    ]
    assert located, (
        "no single error line names the file, its line and missing_entity:\n" + output
    )