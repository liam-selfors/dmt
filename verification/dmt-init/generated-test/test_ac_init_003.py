# hotdocs-criterion: sha256:4948a358959787e921463ca877536736b4b21f5b9a86608105d6a89e474850d1
import re
from pathlib import Path

import dmt_init


def _commented_key_lines(text, key):
    found = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("#"):
            continue
        body = stripped.lstrip("#").strip()
        if re.match(r"^" + re.escape(key) + r"\s*:", body):
            found.append(line)
    return found


def test_ac_init_003_snowflake_profiles_yml(tmp_path):
    directory = tmp_path / "shop"

    dmt_init.scaffold("shop", str(directory), "snowflake")

    profiles = Path(directory) / "profiles.yml"
    assert profiles.is_file(), "profiles.yml was not created"
    text = profiles.read_text(encoding="utf-8")

    assert "type: snowflake" in text, text

    account_lines = _commented_key_lines(text, "account")
    assert account_lines, "no commented 'account' line in profiles.yml:\n" + text

    assert "env_var('DMT_PASSWORD')" in text, text