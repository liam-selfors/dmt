# hotdocs-criterion: sha256:95d1dff7e8fc6781fd4383eddd2c38683b8bed567cdc8e939f45e9a89ee5bb5f
import project_config


FIELDS = [
    "name",
    "version",
    "profile",
    "model_paths",
    "fixture_paths",
    "target_path",
    "packages_install_path",
    "vars",
    "cli_vars",
    "defaults",
    "models",
    "lint",
    "quoting",
    "on_apply_start",
    "on_apply_end",
    "postgres",
]

BARE_KEYS = [
    "version",
    "profile",
    "model-paths",
    "fixture-paths",
    "target-path",
    "packages-install-path",
    "vars",
    "defaults",
    "models",
    "lint",
    "quoting",
    "on-apply-start",
    "on-apply-end",
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def all_field_names(value):
    if isinstance(value, dict):
        return list(value.keys())
    import dataclasses
    if dataclasses.is_dataclass(value):
        return [f.name for f in dataclasses.fields(value)]
    return list(FIELDS) + ["project_dir"]


def test_bare_keys_take_defaults(tmp_path):
    bare_dir = tmp_path / "bare"
    bare_dir.mkdir()
    minimal_dir = tmp_path / "minimal"
    minimal_dir.mkdir()

    bare_text = "name: shop\nconfig-version: 1\n"
    for key in BARE_KEYS:
        bare_text = bare_text + key + ":\n"
    (bare_dir / "dmt_project.yml").write_text(bare_text)
    (minimal_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")

    bare = project_config.load_project(str(bare_dir))
    minimal = project_config.load_project(str(minimal_dir))

    names = set(all_field_names(bare)) | set(all_field_names(minimal)) | set(FIELDS)
    names.discard("project_dir")

    for name in sorted(names):
        assert field(bare, name) == field(minimal, name), name

    # Sanity: the defaults themselves are applied in the minimal case.
    assert field(minimal, "name") == "shop"
    assert field(bare, "version") == "0.1.0"
    assert field(bare, "profile") == "shop"
    assert field(bare, "model_paths") == ["models"]
    assert field(bare, "fixture_paths") == ["fixtures"]
    assert field(bare, "target_path") == "target"
    assert field(bare, "packages_install_path") == "dmt_packages"
    assert field(bare, "vars") == {}
    assert field(bare, "models") == {}
    assert field(bare, "lint") == {}
    assert field(bare, "quoting") == {"identifier": False}
    assert field(bare, "on_apply_start") == []
    assert field(bare, "on_apply_end") == []
    defaults = field(bare, "defaults")
    assert field(defaults, "enforcement") == "auto"
    assert field(defaults, "strict_constraints") is False
    assert field(defaults, "constraint_validation") == "immediate"
    assert field(defaults, "schema") is None
    assert field(defaults, "audit_schema") is None