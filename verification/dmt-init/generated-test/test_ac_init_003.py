# hotdocs-criterion: sha256:f54870b7525c70bbf20da9a9b2a6236e572ad4385faaba54cc30cc66b6fe916c
"""AC-INIT-003: scaffold("shop", dir, "snowflake") writes a snowflake profiles.yml
with `type: snowflake`, a commented `account` line and env_var('DMT_PASSWORD')."""

import os

import dmt_init


def _commented_key_lines(text, key):
    found = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line.startswith("#"):
            continue
        body = line.lstrip("#").strip()
        if body.startswith(key + ":"):
            found.append(raw)
    return found


def test_ac_init_003_snowflake_profiles_yml(tmp_path):
    directory = tmp_path / "shop"
    created = dmt_init.scaffold("shop", str(directory), "snowflake")

    profiles = directory / "profiles.yml"
    assert profiles.is_file(), "profiles.yml was not created"

    created_norm = [os.path.normpath(str(p)) for p in created]
    assert "profiles.yml" in created_norm

    text = profiles.read_text(encoding="utf-8")

    # Then: it contains "type: snowflake"
    assert "type: snowflake" in text

    # Then: a commented "account" line
    account_lines = _commented_key_lines(text, "account")
    assert account_lines, "no commented 'account' line in profiles.yml:\n" + text

    # Then: "env_var('DMT_PASSWORD')"
    assert "env_var('DMT_PASSWORD')" in text

    # The password line is itself commented, per the scaffold description.
    password_lines = _commented_key_lines(text, "password")
    assert password_lines, "no commented 'password' line in profiles.yml:\n" + text
    assert any("env_var('DMT_PASSWORD')" in line for line in password_lines)