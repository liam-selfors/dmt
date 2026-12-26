# hotdocs-criterion: sha256:13198abc8de101d2297c1bf1d4c381da74bc3e213d5b904b96eadb9ba5d31490
import json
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
    "      database: dev\n"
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
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        references: ref('customer')\n"
)


def _dbt_manifest():
    return {
        "metadata": {
            "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v12.json",
            "dbt_version": "1.8.0",
            "project_name": "j",
        },
        "nodes": {},
        "sources": {
            "source.j.raw.orders": {
                "unique_id": "source.j.raw.orders",
                "resource_type": "source",
                "package_name": "j",
                "database": "dev",
                "schema": "main",
                "name": "orders",
                "identifier": "orders",
                "source_name": "raw",
            }
        },
        "macros": {},
        "exposures": {},
        "metrics": {},
        "parent_map": {},
        "child_map": {"source.j.raw.orders": []},
    }


def _make_project(root):
    project = root / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "profiles.yml").write_text(PROFILES_YML)
    (project / "models" / "shop.yml").write_text(MODEL_YML)
    manifest_path = root / "dbt_manifest.json"
    manifest_path.write_text(json.dumps(_dbt_manifest()))
    return project, manifest_path


def test_ac_itask_008_dbt_lineage(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)
    project, manifest_path = _make_project(tmp_path)
    assert not (tmp_path / "nope.json").exists()
    assert not (project / "nope.json").exists()

    capsys.readouterr()
    rc = interop_task.main(
        ["dbt", "lineage", "--project-dir", str(project),
         "--dbt-manifest", str(manifest_path)]
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    lines = [line for line in out.out.splitlines() if line.strip() != ""]
    assert lines == ["orders: 1 source(s), 0 model(s)"]

    rc2 = interop_task.main(
        ["dbt", "lineage", "--project-dir", str(project),
         "--dbt-manifest", "nope.json"]
    )
    out2 = capsys.readouterr()
    assert rc2 == 1
    assert out2.err.strip() != ""