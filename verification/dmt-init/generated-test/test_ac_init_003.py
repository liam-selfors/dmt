# hotdocs-criterion: sha256:1ce35381a7966677f209362bf06912304c29f41e13b510613a8bbe87c2cd4937
import re

import dmt_init


def test_ac_init_003_snowflake_profile(tmp_path):
    directory = tmp_path / "shop"
    created = dmt_init.scaffold("shop", str(directory), "snowflake")

    assert isinstance(created, list)
    normalized = [str(p).replace("\\", "/") for p in created]
    assert "profiles.yml" in normalized

    profiles_path = directory / "profiles.yml"
    assert profiles_path.is_file()
    text = profiles_path.read_text(encoding="utf-8")

    assert "type: snowflake" in text

    lines = text.splitlines()
    commented_account = [
        line for line in lines
        if re.match(r"^\s*#\s*account\s*:", line)
    ]
    assert commented_account, "expected a commented 'account' line in profiles.yml:\n" + text

    uncommented_account = [
        line for line in lines
        if re.match(r"^\s*account\s*:", line)
    ]
    assert not uncommented_account, "the 'account' line must be commented:\n" + text

    assert "env_var('DMT_PASSWORD')" in text