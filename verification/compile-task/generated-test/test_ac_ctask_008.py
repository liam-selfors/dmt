# hotdocs-criterion: sha256:e3ebcc11c0f7b1afea46664f1a97f75e62e541a0f9298a2317576387b776fab3
import os

import compile_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(base, extra_project_yaml=""):
    project_dir = str(base)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n" + extra_project_yaml,
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + repr(os.path.join(project_dir, "dev.duckdb")) + "\n",
    )
    _write(
        os.path.join(project_dir, "models", "orders.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n",
    )
    return project_dir


def _lines(captured):
    return (captured.out + "\n" + captured.err).splitlines()


def test_ac_ctask_008_lint_exit_codes_and_findings(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    # First run: default lint configuration.
    first_dir = _make_project(tmp_path / "first")
    capsys.readouterr()
    rc1 = compile_task.main(["lint", "--project-dir", first_dir])
    captured1 = capsys.readouterr()
    lines1 = [line.strip() for line in _lines(captured1)]

    assert rc1 == 1, (rc1, captured1.out, captured1.err)
    assert any(
        line.startswith("error require-primary-key entity.shop.orders:")
        for line in lines1
    ), lines1
    assert any(
        line.startswith("warn require-description entity.shop.orders:")
        for line in lines1
    ), lines1

    # Second run: primary key downgraded to warn, description off.
    second_dir = _make_project(
        tmp_path / "second",
        "lint:\n"
        "  rules:\n"
        "    require-primary-key: warn\n"
        "    require-description: \"off\"\n",
    )
    capsys.readouterr()
    rc2 = compile_task.main(["lint", "--project-dir", second_dir])
    captured2 = capsys.readouterr()

    assert rc2 == 0, (rc2, captured2.out, captured2.err)