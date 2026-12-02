# hotdocs-criterion: sha256:423ec78cb1aa5b674ddf66825ebf1a07dfde15494755e38bce5c5b8a4f2ebc70
import re

import docs_task


ENTITY_BLOCK = re.compile(r"^\s+([A-Za-z_][A-Za-z0-9_$]*)\s*\{\s*$")
RELATIONSHIP = re.compile(
    r"^\s+[A-Za-z_][A-Za-z0-9_$]*\s+\S+--\S+\s+[A-Za-z_][A-Za-z0-9_$]*\s*:"
)


def write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: ':memory:'\n"
        "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_name\n"
        "        type: varchar(100)\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: ref('customer')\n"
        "  - name: line\n"
        "    columns:\n"
        "      - name: line_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: ref('orders')\n"
    )


def entity_blocks(text):
    names = []
    for line in text.splitlines():
        m = ENTITY_BLOCK.match(line)
        if m:
            names.append(m.group(1))
    return names


def relationship_lines(text):
    return [line for line in text.splitlines() if RELATIONSHIP.match(line)]


def test_erd_export_mermaid_all_and_selected(tmp_path, capsys, monkeypatch):
    project_dir = tmp_path / "proj"
    write_project(project_dir)
    monkeypatch.chdir(project_dir)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    d = str(project_dir)

    # First: whole project to stdout
    rc1 = docs_task.main(
        ["erd", "export", "--project-dir", d, "--profiles-dir", d,
         "--format", "mermaid"]
    )
    out1 = capsys.readouterr().out
    assert rc1 == 0, out1
    assert "erDiagram" in out1
    blocks1 = entity_blocks(out1)
    assert len(blocks1) == 3, out1
    assert sorted(blocks1) == ["customer", "line", "orders"]
    rels1 = relationship_lines(out1)
    assert len(rels1) == 2, out1

    # Second: only orders, written to o.mmd
    rc2 = docs_task.main(
        ["erd", "export", "--project-dir", d, "--profiles-dir", d,
         "--format", "mermaid", "-s", "orders", "--out", "o.mmd"]
    )
    out2 = capsys.readouterr().out
    assert rc2 == 0, out2
    assert "Wrote" in out2

    written = project_dir / "o.mmd"
    assert written.is_file()
    text = written.read_text()
    assert "erDiagram" in text
    blocks2 = entity_blocks(text)
    assert blocks2 == ["orders"], text
    assert relationship_lines(text) == [], text
    assert "--" not in text