# hotdocs-criterion: sha256:a24721886724ff67bcbabb4aa47897a9377eed95e0077b4198407befef8125eb
import re
from pathlib import Path

import docs_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      path: ':memory:'\n"
    "      schema: main\n"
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

BLOCK_RE = re.compile(r"^\s+([A-Za-z_][A-Za-z0-9_$]*) \{\s*$")
REL_RE = re.compile(r"^\s+\S+ \S*--\S* \S+ : \".*\"\s*$")


def _make_project(tmp_path):
    project = tmp_path / "project"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "models" / "shop.yml").write_text(MODEL_YML)
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    (profiles / "profiles.yml").write_text(PROFILES_YML)
    return project, profiles


def _blocks(text):
    names = []
    for line in text.splitlines():
        m = BLOCK_RE.match(line)
        if m:
            names.append(m.group(1))
    return names


def _rels(text):
    return [line for line in text.splitlines() if REL_RE.match(line)]


def test_ac_doct_004_erd_export_mermaid_full_and_selected(tmp_path, capsys, monkeypatch):
    project, profiles = _make_project(tmp_path)
    monkeypatch.chdir(project)

    rc = docs_task.main([
        "erd", "export",
        "--project-dir", str(project),
        "--profiles-dir", str(profiles),
        "--format", "mermaid",
    ])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "erDiagram" in out
    names = _blocks(out)
    assert sorted(names) == ["customer", "line", "orders"], out
    rels = _rels(out)
    assert len(rels) == 2, out

    rc2 = docs_task.main([
        "erd", "export",
        "--project-dir", str(project),
        "--profiles-dir", str(profiles),
        "--format", "mermaid",
        "-s", "orders",
        "--out", "o.mmd",
    ])
    out2 = capsys.readouterr().out
    assert rc2 == 0, out2
    assert "Wrote" in out2

    written = project / "o.mmd"
    assert written.is_file()
    text = written.read_text()
    assert "erDiagram" in text
    assert _blocks(text) == ["orders"], text
    assert _rels(text) == [], text