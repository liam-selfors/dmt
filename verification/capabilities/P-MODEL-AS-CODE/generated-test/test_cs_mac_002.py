# hotdocs-criterion: sha256:ad18b285a3f0a462b75ca6bcd2d4b2272e1a74acf414defb1a38a82763e51b1d
"""CS-MAC-002: an unresolved ref('missing_entity') fails "dmt compile".

Given a project in which an entity references ref('missing_entity')
When "dmt compile" runs
Then it exits 1, writes no manifest, and the error names the model file,
  its line, and "missing_entity"
"""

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

# Lines that can reasonably be "the line" of the offending reference:
# the references value itself, the column item holding it, or the entity.
ACCEPTABLE_LINES = {3, 8, 10}


def _write_project(root):
    project = root / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n"
    )
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: shop.duckdb\n"
        "      schema: main\n"
    )
    (project / "models" / "orders.yml").write_text(MODEL_TEXT)
    return project


def _run(argv):
    try:
        return compile_task.main(argv)
    except SystemExit as exc:  # tolerate a main() that exits instead of returning
        code = exc.code
        if code is None:
            return 0
        return code if isinstance(code, int) else 1


def test_cs_mac_002_unresolved_ref_fails_compile(tmp_path, monkeypatch, capsys):
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.setenv("DMT_PROFILES_DIR", str(project))

    rc = _run([
        "compile",
        "--project-dir", str(project),
        "--profiles-dir", str(project),
    ])

    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err

    # exits 1
    assert rc == 1, "expected exit code 1, got %r; output:\n%s" % (rc, output)

    # writes no manifest
    assert not (project / "target" / "manifest.json").exists(), (
        "a manifest was written despite the compile error"
    )

    # the error names "missing_entity"
    assert "missing_entity" in output, output

    # the error names the model file
    assert "models/orders.yml" in output, output

    # the error names the line: look on lines mentioning the reference first,
    # then fall back to the whole output.
    relevant = [ln for ln in output.splitlines() if "missing_entity" in ln]
    candidates = relevant + [output]
    found_lines = set()
    for text in candidates:
        for m in re.finditer(r"orders\.yml[^\n]*?\b(\d+)\b", text):
            found_lines.add(int(m.group(1)))
    assert found_lines & ACCEPTABLE_LINES, (
        "error does not name the reference's line (one of %r); found %r in:\n%s"
        % (sorted(ACCEPTABLE_LINES), sorted(found_lines), output)
    )