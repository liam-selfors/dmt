# hotdocs-criterion: sha256:9b01584c8eed7e15fa8c348c11adfe606f9f838a6acd2012fa5ba9ac11517f24
"""AC-TSQL-012: validate_physical and table_options per T-SQL variant (R-TSQL-005)."""

from types import SimpleNamespace

import dialect_tsql


def make_node(physical):
    return SimpleNamespace(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical=physical,
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )


def test_validate_physical_synapse():
    d = dialect_tsql.dialect("synapse")
    assert list(d.validate_physical({"distribution": "hash"})) == [
        "distribution_column is required for hash distribution"
    ]
    assert list(
        d.validate_physical({"distribution": "hash", "distribution_column": "id"})
    ) == []


def test_validate_physical_sqlserver():
    d = dialect_tsql.dialect("sqlserver")
    assert list(d.validate_physical({"distribution": "hash"})) == [
        "unknown physical option distribution"
    ]
    assert list(d.validate_physical({"data_compression": "row"})) == []


def test_table_options_per_variant():
    physical = {
        "sqlserver": {"data_compression": "page"},
        "synapse": {"distribution": "replicate"},
    }
    sqlserver = dialect_tsql.dialect("sqlserver")
    synapse = dialect_tsql.dialect("synapse")
    assert sqlserver.table_options(make_node(physical)) == " WITH (DATA_COMPRESSION = PAGE)"
    assert synapse.table_options(make_node(physical)) == (
        " WITH (DISTRIBUTION = REPLICATE, CLUSTERED COLUMNSTORE INDEX)"
    )