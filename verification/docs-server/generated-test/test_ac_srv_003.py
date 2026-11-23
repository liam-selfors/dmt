# hotdocs-criterion: sha256:b4ca17696ab03c670827c7d7056f402298238880f732529e8436afe804dec85f
import pytest

import docs_server


def test_make_server_raises_file_not_found_for_empty_directory(tmp_path):
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    assert list(empty_dir.iterdir()) == []

    server = None
    try:
        with pytest.raises(FileNotFoundError):
            server = docs_server.make_server(str(empty_dir), host="127.0.0.1", port=0)
    finally:
        if server is not None:
            try:
                server.server_close()
            except Exception:
                pass