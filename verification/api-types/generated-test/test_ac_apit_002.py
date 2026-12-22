# hotdocs-criterion: sha256:5fae76be80db3fbef54a4434904c205dce2c3975bcd5a758ef663622cf4e37c2
import copy

import pytest

import api_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


BASE = {
    "title": "t",
    "later": 1,
    "endpoints": [
        {
            "name": "n",
            "kind": "bound",
            "method": "get",
            "path": "/n",
            "later": 2,
        }
    ],
    "shapes": [{"name": "S", "fields": [{"name": "f", "type": "date"}]}],
}


def base():
    return copy.deepcopy(BASE)


def test_defaults_applied_and_unknown_keys_ignored():
    api = api_types.api_from_dict(base())

    assert field(api, "title") == "t"
    assert field(api, "user") is None
    assert field(api, "max_body_bytes") == 1048576
    assert field(api, "missing") == {}

    endpoints = field(api, "endpoints")
    assert len(endpoints) == 1
    endpoint = endpoints[0]
    assert field(endpoint, "name") == "n"
    assert field(endpoint, "kind") == "bound"
    assert field(endpoint, "method") == "get"
    assert field(endpoint, "path") == "/n"
    assert field(endpoint, "access") == "signed_in"
    assert field(endpoint, "status") == 200
    assert field(endpoint, "page_size") == 50
    assert field(endpoint, "refusals") == {}
    assert list(field(endpoint, "lookups")) == []
    assert field(endpoint, "lock") is None

    shapes = field(api, "shapes")
    assert len(shapes) == 1
    shape = shapes[0]
    assert field(shape, "name") == "S"
    fields = field(shape, "fields")
    assert len(fields) == 1
    f = fields[0]
    assert field(f, "name") == "f"
    assert field(f, "type") == "date"
    assert field(f, "required") is True
    assert field(f, "nullable") is False
    assert field(f, "list") is False


def test_missing_endpoint_path_raises_naming_key_and_class():
    d = base()
    del d["endpoints"][0]["path"]
    with pytest.raises(api_types.ApiFormatError) as excinfo:
        api_types.api_from_dict(d)
    message = str(excinfo.value)
    assert "path" in message
    assert "Endpoint" in message


def test_missing_title_raises_naming_key_and_class():
    d = base()
    del d["title"]
    with pytest.raises(api_types.ApiFormatError) as excinfo:
        api_types.api_from_dict(d)
    message = str(excinfo.value)
    assert "title" in message
    assert "Api" in message


def test_bad_kind_raises_naming_value():
    d = base()
    d["endpoints"][0]["kind"] = "create"
    with pytest.raises(api_types.ApiFormatError) as excinfo:
        api_types.api_from_dict(d)
    assert "create" in str(excinfo.value)


def test_non_dict_raises():
    with pytest.raises(api_types.ApiFormatError):
        api_types.api_from_dict([base()])


def test_api_format_error_is_value_error():
    assert issubclass(api_types.ApiFormatError, ValueError)