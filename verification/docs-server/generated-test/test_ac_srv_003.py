# hotdocs-criterion: sha256:ef3b4b3fe55787da4e753f91c17bd767b79d0285596c42f387c0ee9b8e5353ae
"""AC-SRV-003: make_server raises FileNotFoundError for a directory with no index.html."""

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