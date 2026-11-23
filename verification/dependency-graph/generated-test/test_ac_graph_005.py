# hotdocs-criterion: sha256:2896a5967081243ff3eae9e414b5dd1626fe2e8bcc1e36d21d597871da6ef7c6
import dataclasses
from dataclasses import dataclass, field
from typing import Optional

import pytest

import dependency_graph


class _Both:
    """Supports both attribute and dict-style access, like a dataclass or a dict."""

    def __getitem__(self, name):
        try:
            return getattr(self, name)
        except AttributeError:
            raise KeyError(name)

    def get(self, name, default=None):
        return getattr(self, name, default)

    def __contains__(self, name):
        return hasattr(self, name)

    def keys(self):
        return [f.name for f in dataclasses.fields(self)]


@dataclass
class ForeignKey(_Both):
    name: Optional[str] = None
    columns: list = field(default_factory=list)
    ref_unique_id: Optional[str] = None
    referenced_columns: list = field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclass
class Node(_Both):
    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    package: Optional[str] = None
    name: Optional[str] = None
    database: Optional[str] = None
    schema: Optional[str] = None
    source_name: Optional[str] = None
    description: str = ""
    subject_area: Optional[str] = None
    tags: list = field(default_factory=list)
    owner: Optional[str] = None
    meta: dict = field(default_factory=dict)
    columns: list = field(default_factory=list)
    primary_key: object = None
    unique_keys: list = field(default_factory=list)
    foreign_keys: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    indexes: list = field(default_factory=list)
    physical: dict = field(default_factory=dict)
    grants: list = field(default_factory=list)
    renamed_from: Optional[str] = None
    original_file_path: Optional[str] = None


@dataclass
class Manifest(_Both):
    metadata: dict = field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    defaults: dict = field(default_factory=dict)
    nodes: dict = field(default_factory=dict)


def _uid(name):
    return "entity.s." + name


def _node(name, ref=None):
    fks = []
    if ref is not None:
        fks.append(
            ForeignKey(
                name="fk_" + name + "_" + ref,
                columns=[ref + "_id"],
                ref_unique_id=_uid(ref),
                referenced_columns=["id"],
            )
        )
    return Node(
        unique_id=_uid(name),
        resource_type="entity",
        package="s",
        name=name,
        schema="core",
        foreign_keys=fks,
        original_file_path="models/" + name + ".yml",
    )


@pytest.fixture
def manifest():
    nodes = {
        _uid("e0"): _node("e0", "e1"),
        _uid("e1"): _node("e1", "e2"),
        _uid("e2"): _node("e2", "e3"),
        _uid("e3"): _node("e3", "e4"),
        _uid("e4"): _node("e4"),
    }
    return Manifest(
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        project_name="s",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_ac_graph_005_neighborhood(manifest):
    e0, e1, e2, e3, e4 = [_uid("e" + str(i)) for i in range(5)]

    assert list(dependency_graph.neighborhood(manifest, [e2], up=1, down=0)) == [e2, e3]
    assert list(dependency_graph.neighborhood(manifest, [e2], up=None, down=0)) == [
        e2,
        e3,
        e4,
    ]
    assert list(dependency_graph.neighborhood(manifest, [e2], up=0, down=None)) == [
        e0,
        e1,
        e2,
    ]
    assert list(dependency_graph.neighborhood(manifest, [e2], up=0, down=0)) == [e2]

    with pytest.raises(dependency_graph.GraphError):
        dependency_graph.neighborhood(manifest, ["entity.s.zz"])