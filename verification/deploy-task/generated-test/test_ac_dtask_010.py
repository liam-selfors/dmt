# hotdocs-criterion: sha256:f54ad897230961e0877abb6fc9d27be4c9aeb1cfe7fd6ba610d91be6e4e3e4a1
"""AC-DTASK-010: run_results builds the RunResults dict (R-DTASK-008)."""

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_run_results_builds_run_results_dict():
    results = [{"index": 1}]

    out = deploy_task.run_results("apply", "success", results, 1.5)

    assert isinstance(out, dict)

    metadata = field(out, "metadata")
    assert field(metadata, "dmt_schema_version") == 1

    assert field(out, "command") == "apply"
    assert field(out, "status") == "success"
    assert field(out, "elapsed_seconds") == 1.5

    got_results = list(field(out, "results"))
    assert len(got_results) == 1
    assert field(got_results[0], "index") == 1
    assert got_results == [{"index": 1}]