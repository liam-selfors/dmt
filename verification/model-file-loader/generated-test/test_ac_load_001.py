# hotdocs-criterion: sha256:6283cf91d9a660a9a273bd124bb01a0b801e3f719c7eb75bb46fd9029e667245
import os
from types import SimpleNamespace

import model_file_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(project_dir):
    return SimpleNamespace(
        name="shop",
        version="0.1.0",
        project_dir=project_dir,
        profile="shop",
        model_paths=["models"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": None,
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": None,
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )


def test_discover_returns_sorted_yaml_refs_skipping_hidden_and_non_yaml(tmp_path):
    project_dir = str(tmp_path.resolve() / "shop")
    os.makedirs(project_dir)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    content = "version: 1\nentities: []\n"
    _write(os.path.join(project_dir, "models", "b.yml"), content)
    _write(os.path.join(project_dir, "models", "a.yaml"), content)
    _write(os.path.join(project_dir, "models", "sub", "c.yml"), content)
    _write(os.path.join(project_dir, "models", "notes.txt"), "not a model\n")
    _write(os.path.join(project_dir, "models", ".hidden", "d.yml"), content)

    project = _make_project(project_dir)

    refs = model_file_loader.discover(project)
    refs = list(refs)

    rel_paths = [field(r, "rel_path") for r in refs]
    assert rel_paths == ["models/a.yaml", "models/b.yml", "models/sub/c.yml"]

    for r in refs:
        assert field(r, "package") == "shop"
        assert field(r, "model_path") == "models"
        p = field(r, "path")
        assert os.path.isabs(p)
        assert os.path.realpath(p) == os.path.realpath(
            os.path.join(project_dir, *field(r, "rel_path").split("/"))
        )

    a_ref, b_ref, c_ref = refs
    assert field(a_ref, "rel_path") == "models/a.yaml"
    assert field(a_ref, "rel_dir") == ""
    assert field(b_ref, "rel_dir") == ""
    assert field(c_ref, "rel_dir") == "sub"