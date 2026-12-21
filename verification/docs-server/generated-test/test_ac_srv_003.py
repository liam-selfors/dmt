# hotdocs-criterion: sha256:062f89f87647703ab8995265dbd554ac18643cd6a98b7b864d9f7320009b2c72
import pytest

import docs_server


def _close_if_server(value):
    if value is None:
        return
    close = getattr(value, "server_close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def test_ac_srv_003_empty_directory_raises_file_not_found(tmp_path):
    directory = tmp_path / "empty_site"
    directory.mkdir()
    assert list(directory.iterdir()) == []

    server = None
    try:
        with pytest.raises(FileNotFoundError):
            server = docs_server.make_server(str(directory), host="127.0.0.1", port=0)
    finally:
        _close_if_server(server)


def test_ac_srv_003_empty_directory_raises_with_default_port_args(tmp_path):
    directory = tmp_path / "another_empty"
    directory.mkdir()

    server = None
    try:
        with pytest.raises(FileNotFoundError):
            server = docs_server.make_server(str(directory), port=0)
    finally:
        _close_if_server(server)