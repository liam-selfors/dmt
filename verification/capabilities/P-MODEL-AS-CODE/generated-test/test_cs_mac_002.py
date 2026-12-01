# hotdocs-criterion: sha256:3a1105f7cb3c5a017771b8da123916c45949ff1f17a4e34a8f18c6b8180dec3b
"""CS-MAC-002: an unresolved ref('missing_entity') makes "dmt compile" exit 1,
write no manifest, and report the model file, its line and "missing_entity"."""

import re

import compile_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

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
#  1 version
#  2 entities
#  3   - name: orders
#  4     columns
#  5       - name: id
#  6         type
#  7         primary_key
#  8       - name: customer_id
#  9         type
# 10         references: ref('missing_entity')
MODEL_YML = (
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

REFERENCE_LINE = 10
COLUMN_START_LINE = 8


def _make_project(root):
    (root / "dmt_project.yml").write_text(PROJECT_YML)
    (root / "profiles.yml").write_text(PROFILES_YML)
    models = root / "models"
    models.mkdir()
    (models / "orders.yml").write_text(MODEL_YML)


def test_cs_mac_002_unresolved_ref_fails_compile(tmp_path, monkeypatch, capsys):
    project = tmp_path / "proj"
    project.mkdir()
    _make_project(project)

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(project)

    rc = compile_task.main(
        [
            "compile",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )

    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err

    # Exits 1 (compile error).
    assert rc == 1, "expected exit 1, got " + repr(rc) + "; output:\n" + output

    # Writes no manifest.
    assert not (project / "target" / "manifest.json").exists()

    # The error names the unresolved entity.
    assert "missing_entity" in output, output

    # The error names the model file and its line.
    assert "orders.yml" in output, output
    lines = [int(m) for m in re.findall(r"orders\.yml:(\d+)", output)]
    assert lines, "no '<file>:<line>' location in output:\n" + output
    assert any(
        COLUMN_START_LINE <= n <= REFERENCE_LINE for n in lines
    ), "line " + repr(lines) + " does not point at the reference; output:\n" + output

    # The located diagnostic line itself mentions missing_entity.
    located = [
        ln
        for ln in output.splitlines()
        if re.search(r"orders\.yml:\d+", ln) and "missing_entity" in ln
    ]
    assert located, "no single error line names file, line and missing_entity:\n" + output