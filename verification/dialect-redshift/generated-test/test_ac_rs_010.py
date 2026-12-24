# hotdocs-criterion: sha256:ae90f09683400f413826874a3588d8e67cee3715e01b90df706172e0e13fdbd6
import dialect_redshift


def test_ac_rs_010_fold_identifier_lower_cases_with_quoting_off():
    d = dialect_redshift.dialect(quoting=False)

    assert d.fold_identifier("Customer") == "customer"
    assert d.fold_identifier("customer") == "customer"
    assert d.fold_identifier("Order_Items") == "order_items"