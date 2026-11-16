import dataclasses
import os

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass
class ProjectConfig:
    name: str
    version: str
    project_dir: str
    profile: str
    model_paths: list
    target_path: str
    packages_install_path: str
    vars: dict
    cli_vars: dict
    defaults: dict
    models: dict
    lint: dict
    quoting: dict
    on_apply_start: list
    on_apply_end: list


@dataclasses.dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


MODEL_A = """version: 1
entities:
  - name: a
    columns:
      - name: id
        type: integer
      - name: label
        type: string
"""


def _make_project(tmp_path):
    proj = tmp_path / "shop"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\ndefaults:\n  strict_constraints: true\n"
    )
    (proj / "models" / "a.yml").write_text(MODEL_A)
    project = ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=os.path.abspath(str(proj)),
        profile="shop",
        model_paths=["models"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": "main",
            "enforcement": "auto",
            "strict_constraints": True,
            "audit_schema": "main",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )
    target = TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    return project, target


def test_ac_comp_019_manifest_top_level_fields(tmp_path):
    project, target = _make_project(tmp_path)

    result = model_compiler.compile_project(project, target)

    diags = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diags]

    manifest = field(result, "manifest")
    assert manifest is not None

    assert field(manifest, "project_name") == "shop"
    assert field(manifest, "target_name") == "dev"
    assert field(manifest, "adapter_type") == "duckdb"
    assert dict(field(manifest, "defaults")) == {
        "enforcement": "auto",
        "strict_constraints": True,
    }

    metadata = field(manifest, "metadata")
    assert field(metadata, "dmt_schema_version") == 1

    nodes = field(manifest, "nodes")
    assert "entity.shop.a" in nodes, list(nodes)
    node = nodes["entity.shop.a"]
    assert field(node, "name") == "a"
    assert field(node, "original_file_path") == "models/a.yml"