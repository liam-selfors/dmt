# hotdocs-criterion: sha256:ea3eb7b21470dc7e696adf4d385ca4ef8797364725471d6d559a7a16047091c2
import os
from pathlib import Path

import interop_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROJECT_YML = "name: shop\nconfig-version: 1\n"


def profiles_yml(db_path):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + repr(str(db_path)) + "\n"
    )


def model_yml(with_note):
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    schema: main\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: integer\n"
        "        primary_key: true\n"
        "      - name: name\n"
        "        type: string\n"
    )
    if with_note:
        text += (
            "      - name: note\n"
            "        type: string\n"
            "        description: " + repr("A note") + "\n"
        )
    text += (
        "  - name: orders\n"
        "    schema: main\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: integer\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: integer\n"
        "        references: " + repr("ref('customer')") + "\n"
    )
    return text


def snapshot(root):
    root = Path(root)
    result = {}
    if not root.exists():
        return result
    for p in sorted(root.rglob("*")):
        if p.is_file():
            result[p.relative_to(root).as_posix()] = p.read_bytes()
    return result


def make_project(tmp_path, monkeypatch):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(PROJECT_YML, encoding="utf-8")
    (project / "profiles.yml").write_text(
        profiles_yml(tmp_path / "dev.duckdb"), encoding="utf-8"
    )
    (project / "models").mkdir()
    (project / "models" / "shop.yml").write_text(model_yml(False), encoding="utf-8")
    monkeypatch.setenv("DMT_PROFILES_DIR", str(project))
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(project)
    return project


def test_ac_itask_012_check(tmp_path, monkeypatch, capsys):
    project = make_project(tmp_path, monkeypatch)
    d = str(project)
    dbt_dir = project / "dbt"

    rc = interop_task.main(["dbt", "export", "--project-dir", d, "--out", "dbt"])
    capsys.readouterr()
    assert rc == 0
    before = snapshot(dbt_dir)
    assert any(k.endswith("sources/main.yml") for k in before), before.keys()

    # Scenario 1: up to date
    rc = interop_task.main(
        ["dbt", "export", "--project-dir", d, "--out", "dbt", "--check"]
    )
    out = capsys.readouterr()
    assert rc == 0
    assert "dbt files are up to date" in out.out
    assert snapshot(dbt_dir) == before

    # Scenario 2: model changed, extra file added by hand
    (project / "models" / "shop.yml").write_text(model_yml(True), encoding="utf-8")
    (dbt_dir / "extra.yml").write_text("version: 2\n", encoding="utf-8")
    before2 = snapshot(dbt_dir)

    for extra_args in ([], ["--overwrite"]):
        rc = interop_task.main(
            ["dbt", "export", "--project-dir", d, "--out", "dbt", "--check"]
            + extra_args
        )
        out = capsys.readouterr()
        assert rc == 1, extra_args

        lines = out.out.splitlines()
        from_lines = [ln for ln in lines if ln.startswith("--- ")]
        sources_from = [
            ln for ln in from_lines
            if ln[4:].rstrip().replace(os.sep, "/").endswith("sources/main.yml")
        ]
        assert sources_from, out.out
        path = sources_from[0][4:].rstrip("\n")
        if "\t" in path:
            path = path.split("\t")[0]

        added = [
            ln for ln in lines
            if ln.startswith("+") and not ln.startswith("+++") and "note" in ln
        ]
        assert added, out.out

        assert path + " is out of date" in out.err, out.err
        assert "run dmt dbt export --overwrite to regenerate" in out.err
        assert "extra.yml" not in out.err

        assert snapshot(dbt_dir) == before2