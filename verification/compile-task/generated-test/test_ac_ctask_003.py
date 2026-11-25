# hotdocs-criterion: sha256:7275541dcc2288b4b9f77cce481dcc427cc77d7dd9ca7e8510d06bdc7c1fe51e
import argparse
import os

import compile_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROFILES = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_project(root, project_yml, model_yml):
    write(os.path.join(root, "dmt_project.yml"), project_yml)
    write(os.path.join(root, "profiles.yml"), PROFILES)
    write(os.path.join(root, "models", "shop.yml"), model_yml)


def run_compile(project_dir):
    parser = argparse.ArgumentParser()
    compile_task.add_common_arguments(parser)
    args = parser.parse_args(
        [
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
            "--target",
            "dev",
        ]
    )
    for name in ("select", "exclude", "state"):
        if not hasattr(args, name):
            setattr(args, name, None)
    ctx = compile_task.build_context(args)
    return compile_task.compile_context(ctx)


def diags_with(outcome, code):
    return [
        d for d in field(outcome, "diagnostics") if field(d, "code") == code
    ]


def test_physical_and_strict_constraints_diagnostics(tmp_path):
    p1 = tmp_path / "p1"
    make_project(
        str(p1),
        "name: shop\nconfig-version: 1\n",
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "    physical:\n"
        "      duckdb:\n"
        "        cluster_by: [id]\n",
    )

    p2 = tmp_path / "p2"
    make_project(
        str(p2),
        "name: shop\nconfig-version: 1\n"
        "defaults:\n"
        "  strict_constraints: true\n",
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "      - name: amount\n"
        "        type: decimal(10,2)\n"
        "    foreign_keys:\n"
        "      - columns: [customer_id]\n"
        "        references: ref('customer')\n"
        "    checks:\n"
        "      - expression: amount >= 0\n",
    )

    first = run_compile(p1)
    assert field(first, "ok") is False
    assert field(first, "manifest") is None
    e301 = diags_with(first, "E301")
    assert e301, [str(d) for d in field(first, "diagnostics")]
    assert any("cluster_by" in field(d, "message") for d in e301)
    assert any(field(d, "severity") == "error" for d in e301)

    second = run_compile(p2)
    assert field(second, "ok") is False
    assert field(second, "manifest") is None
    e302 = diags_with(second, "E302")
    assert e302, [str(d) for d in field(second, "diagnostics")]
    assert any("strict_constraints" in field(d, "message") for d in e302)
    assert any(field(d, "severity") == "error" for d in e302)