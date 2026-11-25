# hotdocs-criterion: sha256:650e65e0bb17c4de9ec75f87e60318baf97c037962cae35786b283db60c5a418
import os

import compile_task


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
)

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)


def make_project(root, extra=""):
    os.makedirs(os.path.join(str(root), "models"), exist_ok=True)
    with open(os.path.join(str(root), "dmt_project.yml"), "w") as f:
        f.write("name: shop\n" + "config-version: 1\n" + extra)
    with open(os.path.join(str(root), "profiles.yml"), "w") as f:
        f.write(PROFILES_YML)
    with open(os.path.join(str(root), "models", "orders.yml"), "w") as f:
        f.write(MODEL_YML)
    return str(root)


def run_lint(project_dir):
    return compile_task.main(
        [
            "lint",
            "--project-dir",
            project_dir,
            "--profiles-dir",
            project_dir,
            "--target",
            "dev",
        ]
    )


def test_lint_exit_codes_and_findings(tmp_path, capsys):
    first_dir = tmp_path / "first"
    first_dir.mkdir()
    project_dir = make_project(first_dir)

    rc = run_lint(project_dir)
    captured = capsys.readouterr()
    output = captured.out + captured.err
    lines = output.splitlines()

    assert rc == 1, output
    assert any(
        "require-primary-key" in line and "entity.shop.orders" in line
        for line in lines
    ), output
    assert any(
        "require-description" in line and "entity.shop.orders" in line
        for line in lines
    ), output

    second_dir = tmp_path / "second"
    second_dir.mkdir()
    lint_cfg = (
        "lint:\n"
        "  rules:\n"
        "    require-primary-key: warn\n"
        "    require-description: \"off\"\n"
    )
    project_dir2 = make_project(second_dir, lint_cfg)

    rc2 = run_lint(project_dir2)
    captured2 = capsys.readouterr()
    output2 = captured2.out + captured2.err

    assert rc2 == 0, output2