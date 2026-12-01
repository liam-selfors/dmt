# hotdocs-criterion: sha256:39d97435f0f8e3782f3df7dc1d3f706bf808908b9cad775970ef32c9652c5256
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

ENTITY_RE = re.compile(r"^  \S+ \{\s*$")
REL_RE = re.compile(r"^  \S+ \S*--\S* \S+ : \".*\"\s*$")


def make_project(root):
    project = root / "proj"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "profiles.yml").write_text(PROFILES_YML)
    (project / "models" / "shop.yml").write_text(MODEL_YML)
    return project


def entity_blocks(text):
    return [ln for ln in text.splitlines() if ENTITY_RE.match(ln)]


def relationship_lines(text):
    return [ln for ln in text.splitlines() if REL_RE.match(ln)]


def test_ac_doct_004_erd_export_mermaid_all_and_selected(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = make_project(tmp_path)
    monkeypatch.chdir(project)
    d = str(project)

    rc = docs_task.main(["erd", "export", "--project-dir", d, "--format", "mermaid"])
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    out = captured.out
    assert "erDiagram" in out
    lines = out.splitlines()
    first = next(ln for ln in lines if ln.strip())
    assert first.strip() == "erDiagram"
    blocks = entity_blocks(out)
    assert len(blocks) == 3, out
    names = sorted(b.strip()[:-1].strip() for b in blocks)
    assert names == ["customer", "line", "orders"]
    rels = relationship_lines(out)
    assert len(rels) == 2, out

    rc2 = docs_task.main(
        ["erd", "export", "--project-dir", d, "--format", "mermaid",
         "-s", "orders", "--out", "o.mmd"]
    )
    captured2 = capsys.readouterr()
    assert rc2 == 0, captured2.err
    assert "Wrote" in captured2.out

    out_path = Path("o.mmd")
    assert out_path.is_file()
    text = out_path.read_text()
    assert "erDiagram" in text
    blocks2 = entity_blocks(text)
    assert len(blocks2) == 1, text
    assert blocks2[0].strip()[:-1].strip() == "orders"
    assert relationship_lines(text) == [], text
    assert "erDiagram" not in captured2.out