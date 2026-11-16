"""AC-INIT-003: scaffold("shop", dir, "snowflake") writes a profiles.yml
containing "type: snowflake", a commented "account" line and
"env_var('DMT_PASSWORD')"."""

import os

import dmt_init


def _read_profiles(directory):
    path = os.path.join(str(directory), "profiles.yml")
    assert os.path.isfile(path), "profiles.yml was not created"
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def test_snowflake_profiles_yml_contents(tmp_path):
    directory = tmp_path / "shop"

    created = dmt_init.scaffold("shop", str(directory), "snowflake")

    normalized = [str(p).replace("\\", "/") for p in created]
    assert "profiles.yml" in normalized

    text = _read_profiles(directory)

    # The target's adapter type.
    assert "type: snowflake" in text

    # A commented "account" line, e.g. "# account: <account>".
    account_lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip().startswith("#")
        and line.strip().lstrip("#").strip().startswith("account")
    ]
    assert account_lines, "no commented 'account' line found:\n" + text
    assert any(
        line.lstrip("#").strip().startswith("account:") for line in account_lines
    ), "commented account line lacks 'account:' key:\n" + text

    # The secret password key is sourced from the environment.
    assert "env_var('DMT_PASSWORD')" in text


def test_snowflake_profiles_yml_password_line_is_commented(tmp_path):
    directory = tmp_path / "shop"
    dmt_init.scaffold("shop", str(directory), "snowflake")
    text = _read_profiles(directory)

    password_lines = [
        line.strip()
        for line in text.splitlines()
        if "env_var('DMT_PASSWORD')" in line
    ]
    assert password_lines
    assert any(
        line.startswith("#") and line.lstrip("#").strip().startswith("password:")
        for line in password_lines
    ), "password env_var line is not a commented 'password:' line:\n" + text