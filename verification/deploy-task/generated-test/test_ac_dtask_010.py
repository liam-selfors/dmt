# hotdocs-criterion: sha256:20f56fc313ab3049b7912275d195b508f270c132d0cb03cd6c622c8519f3ac35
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