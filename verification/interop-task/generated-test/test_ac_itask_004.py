# hotdocs-criterion: sha256:90c0242ba4e52af5feb4ab867e85bd7fb8e8a98ba89d2c59b9ff4eaa8124c5c5
import os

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
    "    schema: main\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "  - name: orders\n"
    "    schema: main\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        nullable: false\n"
    "        references: ref('customer')\n"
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


def test_ac_itask_004_dbt_export_writes_refuses_and_overwrites(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project = _make_project(tmp_path)
    d = str(project)
    monkeypatch.chdir(d)

    sources_rel = os.path.join("dbt", "sources", "main.yml")
    stg_rel = os.path.join("dbt", "models", "main", "stg_orders.sql")

    # First run: writes the sources file and prints its path relative, as --out was given.
    capsys.readouterr()
    rc1 = interop_task.main(["dbt", "export", "--project-dir", d, "--out", "dbt"])
    out1 = capsys.readouterr().out
    assert rc1 == 0, out1
    sources_file = project / "dbt" / "sources" / "main.yml"
    assert sources_file.is_file()
    assert sources_rel in _lines(out1), out1
    assert not (project / "dbt" / "models" / "main" / "stg_orders.sql").exists()
    first_content = sources_file.read_text()

    # Second run: files exist and --overwrite is absent, so it refuses.
    rc2 = interop_task.main(["dbt", "export", "--project-dir", d, "--out", "dbt"])
    capsys.readouterr()
    assert rc2 == 1
    assert sources_file.read_text() == first_content
    assert not (project / "dbt" / "models" / "main" / "stg_orders.sql").exists()

    # Third run: --overwrite and --contracts, also writes the staging model.
    rc3 = interop_task.main(
        ["dbt", "export", "--project-dir", d, "--out", "dbt", "--overwrite", "--contracts"]
    )
    out3 = capsys.readouterr().out
    assert rc3 == 0, out3
    assert sources_file.is_file()
    assert (project / "dbt" / "models" / "main" / "stg_orders.sql").is_file()
    assert stg_rel in _lines(out3), out3