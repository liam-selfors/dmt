# hotdocs-criterion: sha256:488bfca3d9982d20fe0836eb7b073e9501de0a5e76c8d78b63a458f9448fc89d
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


def make_context(project_dir):
    parser = argparse.ArgumentParser()
    compile_task.add_common_arguments(parser)
    args = parser.parse_args(
        [
            "--project-dir", str(project_dir),
            "--profiles-dir", str(project_dir),
            "--target", "dev",
        ]
    )
    return compile_task.build_context(args)


def build_physical_project(root):
    project_dir = os.path.join(str(root), "physical")
    write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    write(os.path.join(project_dir, "profiles.yml"), PROFILES)
    write(
        os.path.join(project_dir, "models", "orders.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "    primary_key: [id]\n"
        "    physical:\n"
        "      duckdb:\n"
        "        cluster_by: [id]\n",
    )
    return project_dir


def build_strict_project(root):
    project_dir = os.path.join(str(root), "strict")
    write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n"
        "config-version: 1\n"
        "defaults:\n"
        "  strict_constraints: true\n",
    )
    write(os.path.join(project_dir, "profiles.yml"), PROFILES)
    write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "    primary_key: [id]\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "      - name: customer_id\n"
        "        type: integer\n"
        "    primary_key: [id]\n"
        "    foreign_keys:\n"
        "      - columns: [customer_id]\n"
        "        references: ref('customer')\n"
        "    checks:\n"
        "      - expression: id > 0\n",
    )
    return project_dir


def errors_with_code(outcome, code):
    result = []
    for d in field(outcome, "diagnostics"):
        if field(d, "code") == code and field(d, "severity") == "error":
            result.append(d)
    return result


def test_ac_ctask_003_physical_and_strict_diagnostics(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(tmp_path)

    # First project: unknown duckdb physical option cluster_by -> E301
    physical_dir = build_physical_project(tmp_path)
    ctx1 = make_context(physical_dir)
    outcome1 = compile_task.compile_context(ctx1)

    assert field(outcome1, "ok") is False
    assert field(outcome1, "manifest") is None
    e301 = errors_with_code(outcome1, "E301")
    assert e301, [str(d) for d in field(outcome1, "diagnostics")]
    assert any("cluster_by" in field(d, "message") for d in e301), [
        field(d, "message") for d in e301
    ]

    # Second project: strict_constraints with an FK that duckdb resolves to test -> E302
    strict_dir = build_strict_project(tmp_path)
    ctx2 = make_context(strict_dir)
    outcome2 = compile_task.compile_context(ctx2)

    assert field(outcome2, "ok") is False
    assert field(outcome2, "manifest") is None
    e302 = errors_with_code(outcome2, "E302")
    assert e302, [str(d) for d in field(outcome2, "diagnostics")]
    assert any("strict_constraints" in field(d, "message") for d in e302), [
        field(d, "message") for d in e302
    ]