# hotdocs-criterion: sha256:cf8f48483d9e90065df9f30fc10f317a96bc45e308bf10d93359df7060b94465
import os

import interop_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      path: ':memory:'\n"
    "      schema: main\n"
)

CUSTOMER_COLUMNS = (
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: name\n"
    "        type: string\n"
)

NOTE_COLUMN = (
    "      - name: note\n"
    "        type: string\n"
    "        description: A note\n"
)

ORDERS = (
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        references: ref('customer')\n"
)


def model_text(with_note):
    text = "version: 1\nentities:\n  - name: customer\n    columns:\n" + CUSTOMER_COLUMNS
    if with_note:
        text = text + NOTE_COLUMN
    return text + ORDERS


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def snapshot(root):
    result = {}
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            full = os.path.join(dirpath, name)
            with open(full, "rb") as fh:
                data = fh.read()
            result[os.path.relpath(full, root)] = (data, os.stat(full).st_mtime_ns)
    return result


def make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    write(str(project / "dmt_project.yml"), PROJECT_YML)
    write(str(project / "profiles.yml"), PROFILES_YML)
    write(str(project / "models" / "shop.yml"), model_text(False))
    return project


def base_argv(project):
    return [
        "dbt", "export",
        "--project-dir", str(project),
        "--profiles-dir", str(project),
        "--out", "dbt",
    ]


def test_ac_itask_012_check_reports_up_to_date_and_out_of_date(tmp_path, monkeypatch, capsys):
    project = make_project(tmp_path)
    monkeypatch.chdir(str(project))
    dbt_dir = os.path.join(str(project), "dbt")

    # Initial export
    rc = interop_task.main(base_argv(project))
    capsys.readouterr()
    assert rc == 0
    assert os.path.isdir(dbt_dir)

    sources_dir = os.path.join(dbt_dir, "sources")
    source_files = sorted(os.listdir(sources_dir))
    assert len(source_files) == 1, source_files
    sources_name = source_files[0]

    # Part 1: --check with nothing changed
    before = snapshot(dbt_dir)
    rc = interop_task.main(base_argv(project) + ["--check"])
    out, err = capsys.readouterr()
    assert rc == 0
    assert "dbt files are up to date" in out
    assert snapshot(dbt_dir) == before

    # Part 2: add a column to customer and a hand-written extra file
    write(str(project / "models" / "shop.yml"), model_text(True))
    write(os.path.join(dbt_dir, "extra.yml"), "version: 2\n")
    before = snapshot(dbt_dir)

    suffix = "sources/" + sources_name

    for extra_args in (["--check"], ["--check", "--overwrite"]):
        rc = interop_task.main(base_argv(project) + extra_args)
        out, err = capsys.readouterr()
        assert rc == 1, (extra_args, out, err)

        # stderr: "<path> is out of date"
        ood_lines = [line for line in err.splitlines() if line.endswith(" is out of date")]
        assert ood_lines, err
        ood_paths = [line[: -len(" is out of date")] for line in ood_lines]
        matching = [p for p in ood_paths if p.replace(os.sep, "/").endswith(suffix)]
        assert matching, (ood_paths, suffix)
        path = matching[0]
        assert path + " is out of date" in err
        assert "run dmt dbt export --overwrite to regenerate" in err
        assert "extra.yml" not in err

        # stdout: unified diff
        out_lines = out.splitlines()
        from_lines = [line for line in out_lines if line.startswith("--- ")]
        assert any(line.rstrip() == "--- " + path for line in from_lines), (from_lines, path)
        added = [
            line for line in out_lines
            if line.startswith("+") and not line.startswith("+++")
        ]
        assert any("note" in line for line in added), out

        # nothing under dbt changed
        assert snapshot(dbt_dir) == before