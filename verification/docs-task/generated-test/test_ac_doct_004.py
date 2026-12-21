# hotdocs-criterion: sha256:6fe96b9004c9b660f3f1394e37135259f09d3490e6e2d07c20f6839af8b28887
import re

import docs_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: ':memory:'\n"
)

MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        references: \"ref('customer')\"\n"
    "  - name: line\n"
    "    columns:\n"
    "      - name: line_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        references: \"ref('orders')\"\n"
)

ENTITY_BLOCK = re.compile(r"^\s+([A-Za-z_][A-Za-z0-9_$]*)\s*\{\s*$")


def _make_project(tmp_path):
    project = tmp_path / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML, encoding="utf-8")
    (project / "profiles.yml").write_text(PROFILES_YML, encoding="utf-8")
    (project / "models" / "shop.yml").write_text(MODEL_YML, encoding="utf-8")
    return project


def _entity_blocks(text):
    names = []
    for line in text.splitlines():
        m = ENTITY_BLOCK.match(line)
        if m:
            names.append(m.group(1))
    return names


def _relationship_lines(text):
    return [
        line for line in text.splitlines()
        if "--" in line and " : " in line
    ]


def test_erd_export_mermaid_all_and_selected(tmp_path, monkeypatch, capsys):
    project = _make_project(tmp_path)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    # Run from the project directory so a relative --out resolves to the
    # same place whether taken relative to the cwd or the project dir.
    monkeypatch.chdir(project)
    d = str(project)

    rc1 = docs_task.main([
        "erd", "export", "--project-dir", d, "--profiles-dir", d,
        "--format", "mermaid",
    ])
    out1 = capsys.readouterr().out
    assert rc1 == 0, out1

    lines1 = [line for line in out1.splitlines() if line.strip()]
    assert any(line.strip() == "erDiagram" for line in lines1), out1
    blocks1 = _entity_blocks(out1)
    assert len(blocks1) == 3, out1
    assert sorted(blocks1) == ["customer", "line", "orders"], out1
    rels1 = _relationship_lines(out1)
    assert len(rels1) == 2, out1
    joined = "\n".join(rels1)
    assert re.search(r"\bcustomer\b.*--.*\borders\b", joined), out1
    assert re.search(r"\borders\b.*--.*\bline\b", joined), out1

    rc2 = docs_task.main([
        "erd", "export", "--project-dir", d, "--profiles-dir", d,
        "--format", "mermaid", "-s", "orders", "--out", "o.mmd",
    ])
    out2 = capsys.readouterr().out
    assert rc2 == 0, out2
    assert "Wrote" in out2, out2

    target = project / "o.mmd"
    assert target.is_file()
    text = target.read_text(encoding="utf-8")
    assert "erDiagram" in text, text
    blocks2 = _entity_blocks(text)
    assert blocks2 == ["orders"], text
    assert _relationship_lines(text) == [], text
    assert not any("--" in line for line in text.splitlines()), text