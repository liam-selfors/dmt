# hotdocs-criterion: sha256:73a0a6c9d95418dfbb22b8e9c69d21d9218504feae56cae485b0660cc46536d6
import re

import dmt_init


def test_ac_init_003_snowflake_profiles_yml(tmp_path):
    directory = tmp_path / "shop"
    dmt_init.scaffold("shop", str(directory), "snowflake")

    profiles = directory / "profiles.yml"
    assert profiles.is_file(), "profiles.yml was not created"
    text = profiles.read_text(encoding="utf-8")

    assert "type: snowflake" in text

    commented_account = [
        line
        for line in text.splitlines()
        if re.match(r"^\s*#\s*account\s*:", line)
    ]
    assert commented_account, "no commented 'account' line in profiles.yml:\n" + text

    assert "env_var('DMT_PASSWORD')" in text