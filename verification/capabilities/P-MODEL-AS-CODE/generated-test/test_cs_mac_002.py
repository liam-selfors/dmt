# hotdocs-criterion: sha256:d1160f50d8bc52fc982fec752f1a1e704d27d44582f2f973008d8d2e2009a44c
"""CS-MAC-002: an unresolved ref() fails compile with exit 1, writes no
manifest, and the error names the model file, its line and the missing
entity's name."""

import re

import compile_task


DMT_PROJECT_YML = (
    "name: shop\n"
    "config-version: 1\n"
)

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      path: shop.duckdb\n"
    "      schema: main\n"
)

# Line numbers (1-based):
#  1 version: 1
#  2 entities:
#  3   - name: orders
#  4     columns:
#  5       - name: id
#  6         type: bigint
#  7         primary_key: true
#  8       - name: customer_id
#  9         type: bigint
# 10         references: "ref('missing_entity')"
ORDERS_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('missing_entity')\"\n"
)

REFERENCES_LINE = 10
COLUMN_ITEM_LINE = 8


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_project(root):
    project = root / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(DMT_PROJECT_YML)
    (project / "profiles.yml").write_text(PROFILES_YML)
    (project / "models" / "orders.yml").write_text(ORDERS_YML)
    return project


def test_cs_mac_002_unresolved_ref_fails_compile(tmp_path, monkeypatch, capfd):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _make_project(tmp_path)
    monkeypatch.chdir(project)

    code = compile_task.main(
        [
            "compile",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )
    captured = capfd.readouterr()
    output = captured.out + "\n" + captured.err

    # Exits 1: the command ran and found a compile error.
    assert code == 1, output

    # Writes no manifest.
    assert not (project / "target" / "manifest.json").exists()

    # The error names the missing entity.
    assert "missing_entity" in output, output

    # The error names the model file and its line, as "<path>:<line>".
    matches = re.findall(r"orders\.yml:(\d+)", output)
    assert matches, output
    lines = {int(m) for m in matches}
    assert lines & {REFERENCES_LINE, COLUMN_ITEM_LINE}, output

    # The line-bearing error message is the one about missing_entity.
    error_lines = [
        ln for ln in output.splitlines()
        if "orders.yml:" in ln and "missing_entity" in ln
    ]
    assert error_lines, output