# hotdocs-criterion: sha256:a24721886724ff67bcbabb4aa47897a9377eed95e0077b4198407befef8125eb
import re
from pathlib import Path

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
    "        nullable: false\n"
    "        references: \"ref('customer')\"\n"
    "  - name: line\n"
    "    columns:\n"
    "      - name: line_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        nullable: false\n"
    "        references: \"ref('orders')\"\n"
)

ENTITY_RE = re.compile(r"^\s+[A-Za-z_][A-Za-z0-9_$]* \{\s*$")
REL_RE = re.compile(r"^\s+\S+ \S*--\S* \S+ : \"")


def _make_project(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "dmt_project.yml").write_text(PROJECT_YML)
    (root / "profiles.yml").write_text(PROFILES_YML)
    (root / "models").mkdir()
    (root / "models" / "shop.yml").write_text(MODEL_YML)
    return root


def _entity_blocks(text):
    return [ln for ln in text.splitlines() if ENTITY_RE.match(ln)]


def _relationship_lines(text):
    return [ln for ln in text.splitlines() if REL_RE.match(ln)]


def test_erd_export_mermaid_all_and_selected(tmp_path, capsys, monkeypatch):
    project = _make_project(tmp_path / "proj")
    monkeypatch.chdir(project)
    d = str(project)

    rc = docs_task.main(
        ["erd", "export", "--project-dir", d, "--profiles-dir", d,
         "--format", "mermaid"]
    )
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "erDiagram" in out
    blocks = _entity_blocks(out)
    assert len(blocks) == 3, out
    names = sorted(b.strip()[:-1].strip() for b in blocks)
    assert names == ["customer", "line", "orders"]
    rels = _relationship_lines(out)
    assert len(rels) == 2, out

    rc2 = docs_task.main(
        ["erd", "export", "--project-dir", d, "--profiles-dir", d,
         "--format", "mermaid", "-s", "orders", "--out", "o.mmd"]
    )
    out2 = capsys.readouterr().out
    assert rc2 == 0, out2
    assert "Wrote" in out2
    target = project / "o.mmd"
    assert target.is_file()
    text = target.read_text()
    assert "erDiagram" in text
    blocks2 = _entity_blocks(text)
    assert len(blocks2) == 1, text
    assert blocks2[0].strip()[:-1].strip() == "orders"
    assert _relationship_lines(text) == [], text