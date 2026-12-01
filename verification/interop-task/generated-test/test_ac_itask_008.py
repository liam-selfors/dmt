# hotdocs-criterion: sha256:74fdd49fc62d744f74b417a0cbad3e5b204a7adae067f7e22c7f031d10ba81f4
import json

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
                "fqn": ["j", "raw", "orders"],
                "columns": {},
            }
        },
        "macros": {},
        "exposures": {},
        "metrics": {},
        "groups": {},
        "selectors": {},
        "disabled": {},
        "parent_map": {"source.j.raw.orders": []},
        "child_map": {"source.j.raw.orders": []},
    }


def _make_project(tmp_path):
    project = tmp_path / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "profiles.yml").write_text(PROFILES_YML)
    (project / "models" / "shop.yml").write_text(MODEL_YML)
    return project


def test_ac_itask_008_dbt_lineage(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)

    project = _make_project(tmp_path)
    manifest_path = tmp_path / "dbt_manifest.json"
    manifest_path.write_text(json.dumps(_dbt_manifest()))

    rc = interop_task.main(
        ["dbt", "lineage", "--project-dir", str(project),
         "--dbt-manifest", str(manifest_path)]
    )
    out = capsys.readouterr()
    assert rc == 0, out.err
    lines = out.out.splitlines()
    assert "orders: 1 source(s), 0 model(s)" in lines, out.out
    assert not any(line.startswith("customer:") for line in lines), out.out
    assert not any(line.startswith("entity.") for line in lines), out.out

    rc2 = interop_task.main(
        ["dbt", "lineage", "--project-dir", str(project),
         "--dbt-manifest", "nope.json"]
    )
    out2 = capsys.readouterr()
    assert rc2 == 1
    assert out2.err.strip() != ""