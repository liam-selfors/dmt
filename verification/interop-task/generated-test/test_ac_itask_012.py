# hotdocs-criterion: sha256:280087220ac58155a718bd6caca21bb581b734b2406a3b7fb4b2d947b33812d8
import os
from pathlib import Path

import pytest

import interop_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)

CUSTOMER_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: name\n"
    "        type: string\n"
)

CUSTOMER_WITH_NOTE_YML = CUSTOMER_YML + (
    "      - name: note\n"
    "        type: string\n"
    "        description: A note\n"
)

ORDERS_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        references: ref('customer')\n"
)


def snapshot(root):
    result = {}
    for p in sorted(Path(root).rglob("*")):
        if p.is_file():
            result[str(p.relative_to(root))] = p.read_bytes()
    return result


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    d = tmp_path / "shop"
    d.mkdir()
    (d / "dmt_project.yml").write_text(PROJECT_YML, encoding="utf-8")
    (d / "profiles.yml").write_text(PROFILES_YML, encoding="utf-8")
    models = d / "models"
    models.mkdir()
    (models / "customer.yml").write_text(CUSTOMER_YML, encoding="utf-8")
    (models / "orders.yml").write_text(ORDERS_YML, encoding="utf-8")
    monkeypatch.chdir(d)
    return d


def find_customer_sources_file(dbt_dir):
    candidates = []
    for p in sorted((dbt_dir / "sources").glob("*.yml")):
        text = p.read_text(encoding="utf-8")
        if "name: customer" in text:
            candidates.append(p)
    assert len(candidates) == 1, candidates
    return candidates[0]


def test_ac_itask_012_dbt_export_check(project, capsys):
    d = str(project)
    dbt_dir = project / "dbt"

    rc = interop_task.main(["dbt", "export", "--project-dir", d, "--out", "dbt"])
    assert rc == 0
    capsys.readouterr()
    assert dbt_dir.is_dir()

    # Part 1: up-to-date check
    before = snapshot(dbt_dir)
    assert before
    rc = interop_task.main(
        ["dbt", "export", "--project-dir", d, "--out", "dbt", "--check"]
    )
    captured = capsys.readouterr()
    assert rc == 0
    assert "dbt files are up to date" in captured.out
    assert snapshot(dbt_dir) == before

    # Part 2: add a column and a hand-written file
    sources_file = find_customer_sources_file(dbt_dir)
    sources_rel = sources_file.relative_to(project).as_posix()
    (project / "models" / "customer.yml").write_text(
        CUSTOMER_WITH_NOTE_YML, encoding="utf-8"
    )
    (dbt_dir / "extra.yml").write_text("version: 2\n", encoding="utf-8")
    before = snapshot(dbt_dir)

    for extra in ([], ["--overwrite"]):
        argv = ["dbt", "export", "--project-dir", d, "--out", "dbt", "--check"] + extra
        rc = interop_task.main(argv)
        captured = capsys.readouterr()
        assert rc == 1, (extra, captured.out, captured.err)

        out_lines = captured.out.splitlines()
        from_lines = [
            line for line in out_lines
            if line.startswith("--- ") and line.replace("\\", "/").rstrip().endswith(sources_rel)
        ]
        assert from_lines, captured.out
        path = from_lines[0][len("--- "):].split("\t")[0].rstrip("\n")
        assert path.replace("\\", "/").endswith(sources_rel)

        added = [
            line for line in out_lines
            if line.startswith("+") and not line.startswith("+++") and "note" in line
        ]
        assert added, captured.out

        assert path + " is out of date" in captured.err
        assert "run dmt dbt export --overwrite to regenerate" in captured.err
        assert "extra.yml" not in captured.err

        assert snapshot(dbt_dir) == before