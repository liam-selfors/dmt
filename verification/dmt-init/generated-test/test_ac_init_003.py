# hotdocs-criterion: sha256:57e823a54fdb44fa848356684703420718669b4f15695120f76c4db1be1603d0
import dmt_init


def test_ac_init_003_snowflake_profile(tmp_path):
    directory = tmp_path / "shop"
    dmt_init.scaffold("shop", str(directory), "snowflake")

    profiles = directory / "profiles.yml"
    assert profiles.is_file()
    text = profiles.read_text(encoding="utf-8")

    assert "type: snowflake" in text

    lines = text.splitlines()
    commented_account = [
        line for line in lines
        if line.strip().startswith("#")
        and line.strip().lstrip("#").strip().startswith("account:")
    ]
    assert commented_account, "expected a commented account line in:\n" + text

    assert "env_var('DMT_PASSWORD')" in text
    password_lines = [line for line in lines if "env_var('DMT_PASSWORD')" in line]
    assert any(line.strip().startswith("#") for line in password_lines)