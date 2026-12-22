# hotdocs-criterion: sha256:5c7a87388095708f9b93a26310af34cb809c60673ae7685e9c3e95e6781fbdd4
"""AC-CFG-008: bare (null-valued) optional keys in dmt_project.yml take their defaults."""

import project_config


FIELDS = [
    "name",
    "version",
    "project_dir",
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


def _write_project(directory, text):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dmt_project.yml").write_text(text, encoding="utf-8")
    return directory


def test_ac_cfg_008_bare_optional_keys_take_defaults(tmp_path):
    minimal_text = "name: shop\nconfig-version: 1\n"
    bare_text = minimal_text + "".join(key + ":\n" for key in BARE_KEYS)

    bare_dir = _write_project(tmp_path / "bare", bare_text)
    minimal_dir = _write_project(tmp_path / "minimal", minimal_text)

    bare_result = project_config.load_project(str(bare_dir))
    minimal_result = project_config.load_project(str(minimal_dir))

    for name in FIELDS:
        if name == "project_dir":
            continue
        bare_value = field(bare_result, name)
        minimal_value = field(minimal_result, name)
        assert bare_value == minimal_value, (
            "field " + repr(name) + " differs: bare=" + repr(bare_value)
            + " minimal=" + repr(minimal_value)
        )

    # Sanity: the minimal result carries the documented defaults, so equality
    # above means the bare keys really took their defaults.
    assert field(minimal_result, "name") == "shop"
    assert field(minimal_result, "version") == "0.1.0"
    assert field(minimal_result, "profile") == "shop"
    assert field(minimal_result, "model_paths") == ["models"]
    assert field(minimal_result, "fixture_paths") == ["fixtures"]
    assert field(minimal_result, "target_path") == "target"
    assert field(minimal_result, "packages_install_path") == "dmt_packages"
    assert field(minimal_result, "vars") == {}
    assert field(minimal_result, "models") == {}
    assert field(minimal_result, "lint") == {}
    assert field(minimal_result, "quoting") == {"identifier": False}
    assert field(minimal_result, "on_apply_start") == []
    assert field(minimal_result, "on_apply_end") == []
    assert field(minimal_result, "defaults") == {
        "schema": None,
        "enforcement": "auto",
        "strict_constraints": False,
        "audit_schema": None,
        "constraint_validation": "immediate",
    }