# hotdocs-criterion: sha256:055350af19138ced629a35d46e97f45b6e9e6596a32d86720419039b20a7fa91
import os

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
    "    foreign_keys:\n"
    "      - columns: [customer_id]\n"
    "        references: ref('missing_entity')\n"
)


def _make_project(root):
    project = root / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "profiles.yml").write_text(PROFILES_YML)
    models = project / "models"
    models.mkdir()
    (models / "orders.yml").write_text(ORDERS_YML)
    return project


def test_dbt_export_fails_on_unresolved_ref_and_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)

    project = _make_project(tmp_path)

    rc = interop_task.main(
        ["dbt", "export", "--project-dir", str(project), "--out", "dbt"]
    )
    captured = capsys.readouterr()

    assert rc == 1
    assert "missing_entity" in captured.err
    # No dbt directory anywhere "--out dbt" could resolve to.
    assert not os.path.exists(os.path.join(str(work), "dbt"))
    assert not os.path.exists(os.path.join(str(project), "dbt"))
    assert not os.path.exists(os.path.join(str(tmp_path), "dbt"))