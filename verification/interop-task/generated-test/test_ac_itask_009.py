# hotdocs-criterion: sha256:dd05444adb5972f60506614d7dc030980499728fa79fd1a8bca6c0a477d5c775
import os

import interop_task


DMT_PROJECT = "name: shop\nconfig-version: 1\n"

PROFILES = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      path: dev.duckdb\n"
    "      schema: main\n"
)

ORDERS = (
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
    project = root / "proj"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(DMT_PROJECT)
    (project / "profiles.yml").write_text(PROFILES)
    (project / "models" / "orders.yml").write_text(ORDERS)
    return project


def test_ac_itask_009_unresolved_ref_fails_without_writing(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _make_project(tmp_path)
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    rc = interop_task.main(
        ["dbt", "export", "--project-dir", str(project), "--out", "dbt"]
    )
    captured = capsys.readouterr()

    assert rc == 1
    assert "missing_entity" in captured.err
    assert not os.path.exists(os.path.join(str(project), "dbt"))
    assert not os.path.exists(os.path.join(str(cwd), "dbt"))