# hotdocs-criterion: sha256:6aa1e87e0456d4bef065e315b22a3de1b4bbbc063b9e463e1298556b38ce8a99
import os

import interop_task


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "    primary_key: [order_id]\n"
    "    foreign_keys:\n"
    "      - columns: [customer_id]\n"
    "        references: \"ref('missing_entity')\"\n"
)


def _make_project(root):
    project = root / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    models = project / "models"
    models.mkdir()
    (models / "orders.yml").write_text(MODEL_YML, encoding="utf-8")
    db_path = str(root / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
        "      threads: 1\n"
    )
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    return project


def test_dbt_export_compile_failure_returns_1_and_writes_nothing(
    tmp_path, monkeypatch, capsys
):
    work = tmp_path / "work"
    work.mkdir()
    project = _make_project(tmp_path)
    monkeypatch.chdir(work)
    monkeypatch.setenv("DMT_PROFILES_DIR", str(project))
    monkeypatch.setenv("DBT_PROFILES_DIR", str(project))

    rc = interop_task.main(
        [
            "dbt",
            "export",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
            "--out",
            "dbt",
        ]
    )
    captured = capsys.readouterr()

    assert rc == 1
    assert "missing_entity" in captured.err
    assert not (work / "dbt").exists()
    assert not (project / "dbt").exists()
    assert not os.path.exists(os.path.join(os.getcwd(), "dbt"))