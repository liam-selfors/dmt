# hotdocs-criterion: sha256:967cbb55e07a333b9e2636371157e83503708bc36c2f05bc1a16e60dbe9e51cf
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
    "      schema: main\n"
    "      path: dev.duckdb\n"
)

MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: score\n"
    "        type: integer\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        nullable: false\n"
    "        references: \"ref('customer')\"\n"
)


def _make_project(root):
    project = root / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "profiles.yml").write_text(PROFILES_YML)
    (project / "models" / "shop.yml").write_text(MODEL_YML)
    return project


def _lines(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def test_ac_itask_004_dbt_export_writes_refuses_then_overwrites(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project = _make_project(tmp_path)
    directory = str(project)
    monkeypatch.chdir(directory)

    capsys.readouterr()

    # First run: writes the sources file and prints its relative path.
    rc1 = interop_task.main(["dbt", "export", "--project-dir", directory, "--out", "dbt"])
    out1 = capsys.readouterr().out
    assert rc1 == 0, out1

    sources_dir = project / "dbt" / "sources"
    assert sources_dir.is_dir(), "dbt/sources was not written under the current directory"
    source_files = sorted(p.name for p in sources_dir.glob("*.yml"))
    assert len(source_files) == 1, source_files
    schema = source_files[0][: -len(".yml")]
    assert (sources_dir / (schema + ".yml")).is_file()

    expected_line = os.path.join("dbt", "sources/" + schema + ".yml")
    assert expected_line == "dbt/sources/" + schema + ".yml"
    assert expected_line in _lines(out1), out1

    # Second run: files exist and --overwrite is absent -> refused.
    rc2 = interop_task.main(["dbt", "export", "--project-dir", directory, "--out", "dbt"])
    capsys.readouterr()
    assert rc2 == 1

    # Third run: --overwrite and --contracts -> succeeds and writes the staging model.
    rc3 = interop_task.main(
        ["dbt", "export", "--project-dir", directory, "--out", "dbt", "--overwrite", "--contracts"]
    )
    out3 = capsys.readouterr().out
    assert rc3 == 0, out3

    stg_orders = Path(directory) / "dbt" / "models" / schema / "stg_orders.sql"
    assert stg_orders.is_file(), "dbt/models/" + schema + "/stg_orders.sql was not written"
    assert (sources_dir / (schema + ".yml")).is_file()