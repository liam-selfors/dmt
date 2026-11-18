# hotdocs-criterion: sha256:9e7313bc873c010261f1280bafbad158a3f1597619d53bc1bd1457c851a8b9db
import os

import dmt_init


def _read_profiles(directory):
    path = os.path.join(str(directory), "profiles.yml")
    assert os.path.isfile(path), "profiles.yml was not created at " + repr(path)
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def test_ac_init_003_snowflake_profiles_has_type_commented_account_and_password_env_var(tmp_path):
    directory = tmp_path / "shop"

    dmt_init.scaffold("shop", str(directory), "snowflake")

    text = _read_profiles(directory)

    # Then it contains "type: snowflake"
    assert "type: snowflake" in text, "missing 'type: snowflake' in profiles.yml:\n" + text

    # ... a commented "account" line
    lines = text.splitlines()
    commented_account = [
        line
        for line in lines
        if line.strip().startswith("#")
        and line.strip().lstrip("#").strip().startswith("account:")
    ]
    assert commented_account, "no commented 'account' line in profiles.yml:\n" + text

    # The account key must not appear as an active (uncommented) key.
    active_account = [
        line
        for line in lines
        if not line.strip().startswith("#") and line.strip().startswith("account:")
    ]
    assert not active_account, "account line is not commented:\n" + text

    # ... and "env_var('DMT_PASSWORD')"
    assert "env_var('DMT_PASSWORD')" in text, (
        "missing env_var('DMT_PASSWORD') in profiles.yml:\n" + text
    )


def test_ac_init_003_scaffold_reports_profiles_yml_created(tmp_path):
    directory = tmp_path / "shop"

    created = dmt_init.scaffold("shop", str(directory), "snowflake")

    normalized = [str(p).replace("\\", "/") for p in created]
    assert "profiles.yml" in normalized, "profiles.yml not in created list: " + repr(normalized)
    text = _read_profiles(directory)
    assert "type: snowflake" in text