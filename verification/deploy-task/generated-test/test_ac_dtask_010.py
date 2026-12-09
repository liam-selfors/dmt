# hotdocs-criterion: sha256:3f18083c1c92cadd5fd81c47d477f8423379d013d2cc8477a8aae16cee651531
"""AC-DTASK-010: run_results builds the RunResults dict (covers R-DTASK-008)."""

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