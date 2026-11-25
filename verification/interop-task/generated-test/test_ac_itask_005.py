# hotdocs-criterion: sha256:0d605ebd25e4509480a0197f2595786aa26079b62729a5b9f53db2722ddfcb5e
import json
import os

import interop_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(root):
    project_dir = os.path.join(root, "proj")
    os.makedirs(project_dir)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n" + "profile: shop\n",
    )
    db_path = os.path.join(root, "dev.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n",
    )
    _write(
        os.path.join(project_dir, "models", "customer.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "      - name: customer_name\n"
        + "        type: varchar(100)\n",
    )
    return project_dir


def _build_dbt_manifest(root):
    source_id = "source.analytics.main.customer"
    model_id = "model.analytics.stg_customer"
    manifest = {
        "metadata": {
            "dbt_schema_version": "https://schemas.getdbt.com/dbt/manifest/v12.json",
            "dbt_version": "1.8.0",
            "project_name": "analytics",
            "adapter_type": "duckdb",
        },
        "nodes": {
            model_id: {
                "resource_type": "model",
                "unique_id": model_id,
                "name": "stg_customer",
                "package_name": "analytics",
                "fqn": ["analytics", "stg_customer"],
                "database": None,
                "schema": "analytics",
                "alias": "stg_customer",
                "identifier": "stg_customer",
                "config": {"materialized": "view"},
                "depends_on": {"macros": [], "nodes": [source_id]},
            }
        },
        "sources": {
            source_id: {
                "resource_type": "source",
                "unique_id": source_id,
                "name": "customer",
                "source_name": "main",
                "package_name": "analytics",
                "fqn": ["analytics", "main", "customer"],
                "database": None,
                "schema": "main",
                "identifier": "customer",
            }
        },
        "macros": {},
        "exposures": {},
        "metrics": {},
        "groups": {},
        "selectors": {},
        "disabled": {},
        "parent_map": {model_id: [source_id], source_id: []},
        "child_map": {source_id: [model_id], model_id: []},
    }
    path = os.path.join(root, "dbt", "manifest.json")
    _write(path, json.dumps(manifest, indent=2))
    return path


def test_dbt_lineage_prints_entity_name_counts_and_model_ids(tmp_path, capsys):
    root = str(tmp_path)
    project_dir = _build_project(root)
    manifest_path = _build_dbt_manifest(root)

    rc = interop_task.main(
        [
            "dbt",
            "lineage",
            "--project-dir",
            project_dir,
            "--profiles-dir",
            project_dir,
            "--dbt-manifest",
            manifest_path,
        ]
    )
    captured = capsys.readouterr()
    out = captured.out

    assert rc == 0, "stdout:\n" + out + "\nstderr:\n" + captured.err
    lines = out.splitlines()
    assert "customer: 1 source(s), 1 model(s)" in [ln.strip() for ln in lines], out

    header_index = next(
        i for i, ln in enumerate(lines)
        if ln.strip() == "customer: 1 source(s), 1 model(s)"
    )
    # The header itself is not indented and uses the entity name, not its unique id.
    assert not lines[header_index].startswith((" ", "\t"))
    assert "entity.shop.customer:" not in out

    indented = [
        ln for ln in lines[header_index + 1:]
        if ln[:1] in (" ", "\t") and ln.strip() == "model.analytics.stg_customer"
    ]
    assert indented, out