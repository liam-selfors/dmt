# hotdocs-criterion: sha256:56a6ffcf8a097628455b7155b3cf6a8cac6f9ddc4c6315ec352eb349e0efac6b
"""CS-MAC-002: an unresolved ref('missing_entity') makes `dmt compile`
exit 1, write no manifest, and report the model file, its line and the
missing entity name."""

import re

import compile_task


MODEL_LINES = [
    "version: 1",
    "entities:",
    "  - name: customer",
    "    columns:",
    "      - name: customer_id",
    "        type: bigint",
    "        primary_key: true",
    "  - name: orders",
    "    columns:",
    "      - name: id",
    "        type: bigint",
    "        primary_key: true",
    "      - name: customer_id",
    "        type: bigint",
    "        references: \"ref('missing_entity')\"",
]

PROFILES_LINES = [
    "shop:",
    "  target: dev",
    "  outputs:",
    "    dev:",
    "      type: duckdb",
    "      path: shop.duckdb",
    "      schema: main",
]


def _line_number(lines, needle):
    for index, text in enumerate(lines, start=1):
        if needle in text:
            return index
    raise AssertionError("needle not found: " + repr(needle))


def _build_project(root):
    (root / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (root / "profiles.yml").write_text("\n".join(PROFILES_LINES) + "\n")
    models = root / "models"
    models.mkdir()
    (models / "orders.yml").write_text("\n".join(MODEL_LINES) + "\n")


def test_compile_with_missing_ref_fails_and_names_file_line_and_entity(
    tmp_path, monkeypatch, capfd
):
    project = tmp_path / "proj"
    project.mkdir()
    _build_project(project)

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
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

    assert code == 1, "expected exit 1, got " + repr(code) + "\n" + output

    assert not (project / "target" / "manifest.json").exists(), (
        "manifest.json must not be written on a compile error"
    )

    assert "missing_entity" in output, output
    assert "orders.yml" in output, output

    references_line = _line_number(MODEL_LINES, "references:")
    column_item_line = references_line - 2
    accepted = {references_line, column_item_line}

    found = [int(m) for m in re.findall(r"orders\.yml:(\d+)", output)]
    assert found, "error does not name the model file with a line: " + output
    assert any(n in accepted for n in found), (
        "expected line in "
        + repr(sorted(accepted))
        + ", got "
        + repr(found)
        + "\n"
        + output
    )

    matching = [
        line
        for line in output.splitlines()
        if "missing_entity" in line and re.search(r"orders\.yml:\d+", line)
    ]
    assert matching, (
        "no single error line names the file, its line and missing_entity:\n"
        + output
    )