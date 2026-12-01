# hotdocs-criterion: sha256:d7c0b0d991a8044d641d6dda0dfb44c0dd714b95b00fdb6942daf5e813d93455
import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_dtask_010_run_results_builds_dict():
    results = [{"index": 1}]
    out = deploy_task.run_results("apply", "success", results, 1.5)

    assert isinstance(out, dict)

    metadata = field(out, "metadata")
    assert field(metadata, "dmt_schema_version") == 1

    assert field(out, "command") == "apply"
    assert field(out, "status") == "success"
    assert field(out, "elapsed_seconds") == 1.5
    assert field(out, "results") == [{"index": 1}]


def test_ac_dtask_010_metadata_is_fresh_each_call():
    first = deploy_task.run_results("apply", "success", [{"index": 1}], 1.5)
    second = deploy_task.run_results("apply", "success", [{"index": 1}], 1.5)

    m1 = field(first, "metadata")
    m2 = field(second, "metadata")
    assert field(m1, "dmt_schema_version") == 1
    assert field(m2, "dmt_schema_version") == 1
    # Fresh metadata: a new dict object per call, not a shared one.
    assert m1 is not m2