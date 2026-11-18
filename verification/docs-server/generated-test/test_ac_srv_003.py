# hotdocs-criterion: sha256:db7dc8ab07a15974d03c5750192dc853b20cb7fef8f83ee46892155e435a159a
import pytest

import docs_server


def test_make_server_raises_file_not_found_for_empty_directory(tmp_path):
    empty_dir = tmp_path / "site"
    empty_dir.mkdir()
    assert list(empty_dir.iterdir()) == []

    server = None
    with pytest.raises(FileNotFoundError):
        server = docs_server.make_server(str(empty_dir), host="127.0.0.1", port=0)

    # Defensive cleanup in case an implementation wrongly returned a server.
    if server is not None:
        try:
            server.server_close()
        except Exception:
            pass