# hotdocs-criterion: sha256:e9195b5a7658b75d656a8265166ced4efa0215442eee70462a149f9e217019a7
"""AC-COMP-035: check_problem and default_problem apply the compiler's own rules (R-COMP-025)."""

import model_compiler


def test_check_problem_reasons():
    assert model_compiler.check_problem("(email ~ '^a'::text)", ["id", "Email"], "postgres") is None
    assert (
        model_compiler.check_problem("email = 'a'", ["id"], "postgres")
        == "it names email, which isn't a column of the model"
    )
    assert model_compiler.check_problem("id > (((", ["id"], "postgres") == "it doesn't parse as SQL"
    assert model_compiler.check_problem("id > 1", ["ID"]) is None


def test_default_problem_string_defaults():
    assert model_compiler.default_problem("'it''s'") is None
    assert model_compiler.default_problem("-1.5") is None
    assert model_compiler.default_problem("CURRENT_DATE") is None
    reason = "it isn't a literal, current_timestamp or current_date"
    assert model_compiler.default_problem("gen_random_uuid()") == reason
    assert model_compiler.default_problem("'a'::text") == reason


def test_default_problem_raw_defaults():
    assert model_compiler.default_problem("gen_random_uuid()", raw=True) is None
    one_backslash = "('a" + "\\" + "b'::text || 'c'::text)"
    assert one_backslash.count("\\") == 1
    assert model_compiler.default_problem(one_backslash, raw=True) == "it can't be scanned"
    assert (
        model_compiler.default_problem("now(); drop table t", raw=True)
        == "; outside a string literal"
    )
    assert (
        model_compiler.default_problem("(1 +" + "\n" + "1)", raw=True)
        == "it spans more than one line"
    )
    assert model_compiler.default_problem("", raw=True) == "it is empty"