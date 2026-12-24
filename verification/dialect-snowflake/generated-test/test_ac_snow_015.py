# hotdocs-criterion: sha256:91113e38caa7c44c52021a85cfa8ad843b9e85c22171eb2bedb787d5302aa265
import dialect_snowflake


def test_ac_snow_015_fold_identifier_upper_cases():
    d = dialect_snowflake.dialect(quoting=False)
    assert d.fold_identifier("Customer") == "CUSTOMER"
    assert d.fold_identifier("CUSTOMER") == "CUSTOMER"
    assert d.fold_identifier("Order_Items") == "ORDER_ITEMS"


def test_ac_snow_015_fold_identifier_via_class():
    d = dialect_snowflake.SnowflakeDialect(quoting=False)
    results = [d.fold_identifier(n) for n in ("Customer", "CUSTOMER", "Order_Items")]
    assert results == ["CUSTOMER", "CUSTOMER", "ORDER_ITEMS"]