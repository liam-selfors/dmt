# hotdocs-criterion: sha256:638708951096ee2621b841282de54c4ab09427ef3d5e09e22fbe5588da6e5db8
import type_system


def test_ac_type_005_string_family_widening_and_narrowing():
    pairs = [
        ("string(10)", "string(20)"),
        ("string(20)", "string(10)"),
        ("char(4)", "string(4)"),
        ("string(9)", "string"),
        ("string", "string(9)"),
    ]
    expected = ["widening", "narrowing", "widening", "widening", "narrowing"]

    results = []
    for old_text, new_text in pairs:
        old = type_system.parse_type(old_text)
        new = type_system.parse_type(new_text)
        results.append(type_system.classify_change(old, new))

    assert results == expected, (
        "classify_change results for "
        + repr(pairs)
        + " were "
        + repr(results)
        + ", expected "
        + repr(expected)
    )