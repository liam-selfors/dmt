# hotdocs-criterion: sha256:62f1bd5d54157403492046d898fe8198a7764aab82dae3034a3d4eadd2ec8609
import os
from pathlib import Path

import interop_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      path: dev.duckdb\n"
    "      schema: main\n"
)

MODEL_BASE = (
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

MODEL_NOTE = (
    "      - name: note\n"
    "        type: string\n"
    "        description: A note\n"
)

MODEL_ORDERS = (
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
            result[p.relative_to(root).as_posix()] = p.read_bytes()
    return result


def make_project(tmp_path):
    proj = tmp_path / "shop"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text(PROJECT_YML, encoding="utf-8")
    (proj / "profiles.yml").write_text(PROFILES_YML, encoding="utf-8")
    (proj / "models" / "shop.yml").write_text(MODEL_BASE + MODEL_ORDERS, encoding="utf-8")
    return proj


def base_argv(proj):
    return ["dbt", "export", "--project-dir", str(proj), "--profiles-dir", str(proj), "--out", "dbt"]


def find_customer_sources_file(dbt_dir):
    candidates = []
    for p in sorted((dbt_dir / "sources").glob("*.yml")):
        text = p.read_text(encoding="utf-8")
        if "customer" in text:
            candidates.append(p)
    assert len(candidates) == 1, candidates
    return candidates[0]


def test_check_up_to_date_then_out_of_date(tmp_path, monkeypatch, capsys):
    proj = make_project(tmp_path)
    # Run from inside the project so --out resolves the same either way.
    monkeypatch.chdir(proj)
    dbt_dir = proj / "dbt"

    rc = interop_task.main(base_argv(proj))
    assert rc == 0
    capsys.readouterr()
    assert dbt_dir.is_dir()
    before = snapshot(dbt_dir)
    assert before

    # --check right after export: up to date
    rc = interop_task.main(base_argv(proj) + ["--check"])
    out, err = capsys.readouterr()
    assert rc == 0
    assert "dbt files are up to date" in out
    assert snapshot(dbt_dir) == before

    sources_file = find_customer_sources_file(dbt_dir)
    sources_rel = sources_file.relative_to(dbt_dir).as_posix()

    # Add a column note to customer and a hand-written extra file
    (proj / "models" / "shop.yml").write_text(
        MODEL_BASE + MODEL_NOTE + MODEL_ORDERS, encoding="utf-8"
    )
    (dbt_dir / "extra.yml").write_text("hand: written\n", encoding="utf-8")
    before = snapshot(dbt_dir)

    for extra_args in (["--check"], ["--check", "--overwrite"]):
        rc = interop_task.main(base_argv(proj) + extra_args)
        out, err = capsys.readouterr()
        assert rc == 1, (extra_args, out, err)

        lines = out.splitlines()
        from_lines = [l for l in lines if l.startswith("--- ")]
        assert from_lines, out
        matching = [
            l for l in from_lines
            if l[4:].split("\t")[0].replace("\\", "/").endswith("dbt/" + sources_rel)
        ]
        assert len(matching) == 1, (from_lines, sources_rel)
        path = matching[0][4:].split("\t")[0]

        added = [l for l in lines if l.startswith("+") and not l.startswith("+++")]
        assert any("note" in l for l in added), out

        assert path + " is out of date" in err
        assert "run dmt dbt export --overwrite to regenerate" in err
        assert "extra.yml" not in err

        assert snapshot(dbt_dir) == before