# hotdocs-criterion: sha256:223a212d53d59f00078ffb4689e53bf7f93542bba84c39cbdc65609c4bf351be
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

    got_results = field(out, "results")
    assert list(got_results) == [{"index": 1}]