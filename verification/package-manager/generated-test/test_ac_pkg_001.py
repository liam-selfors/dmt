import os
import dataclasses
from dataclasses import dataclass, field as dc_field

import pytest

import package_manager


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _norm(v):
    # kind may be a plain string or a str-valued enum
    return getattr(v, "value", v)


@dataclass
class ProjectConfig:
    name: str
    version: str = "0.1.0"
    project_dir: str = ""
    profile: str = ""
    model_paths: list = dc_field(default_factory=lambda: ["models"])
    target_path: str = "target"
    packages_install_path: str = "dmt_packages"
    vars: dict = dc_field(default_factory=dict)
    cli_vars: dict = dc_field(default_factory=dict)
    defaults: dict = dc_field(
        default_factory=lambda: {
            "schema": None,
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": None,
        }
    )
    models: dict = dc_field(default_factory=dict)
    lint: dict = dc_field(default_factory=dict)
    quoting: dict = dc_field(default_factory=lambda: {"identifier": False})
    on_apply_start: list = dc_field(default_factory=list)
    on_apply_end: list = dc_field(default_factory=list)


def _make_project(base, name, packages_yml=None):
    project_dir = os.path.abspath(os.path.join(str(base), name))
    os.makedirs(project_dir, exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w", encoding="utf-8") as fh:
        fh.write("name: %s\nconfig-version: 1\n" % name)
    if packages_yml is not None:
        with open(os.path.join(project_dir, "packages.yml"), "w", encoding="utf-8") as fh:
            fh.write(packages_yml)
    return ProjectConfig(name=name, project_dir=project_dir, profile=name)


def _spec_tuple(spec):
    return (
        _norm(field(spec, "kind")),
        field(spec, "location"),
        field(spec, "revision"),
        field(spec, "subdirectory"),
    )


def test_ac_pkg_001_read_packages_parses_and_validates(tmp_path):
    shop = _make_project(
        tmp_path,
        "shop",
        "packages:\n"
        "  - local: \"../dims\"\n"
        "  - git: \"https://u:tok@h/x.git\"\n"
        "    revision: \"v1\"\n",
    )
    specs = package_manager.read_packages(shop)
    specs = list(specs)
    assert len(specs) == 2
    assert _spec_tuple(specs[0]) == ("local", "../dims", None, None)
    assert _spec_tuple(specs[1]) == ("git", "https://u:tok@h/x.git", "v1", None)

    both = _make_project(
        tmp_path,
        "both",
        "packages:\n"
        "  - local: \"a\"\n"
        "    git: \"b\"\n",
    )
    no_revision = _make_project(
        tmp_path,
        "norev",
        "packages:\n"
        "  - git: \"b\"\n",
    )
    unknown_key = _make_project(
        tmp_path,
        "unknown",
        "packages:\n"
        "  - local: \"a\"\n"
        "    colour: 1\n",
    )
    for bad in (both, no_revision, unknown_key):
        with pytest.raises(package_manager.PackageError):
            package_manager.read_packages(bad)

    empty = _make_project(tmp_path, "nopkgs", None)
    assert not os.path.exists(os.path.join(empty.project_dir, "packages.yml"))
    result = package_manager.read_packages(empty)
    assert list(result) == []