import json

from typer.testing import CliRunner

from apps.cli.main import app


def test_data_doctor_json_contract_is_stable() -> None:
    result = CliRunner().invoke(app, ["data", "doctor", "--json"])

    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert {
        "schema_version",
        "providers",
        "latest_fetches",
        "quality_issue_counts",
        "conflict_count",
        "coverage",
        "pit_query_healthy",
        "degraded_mode",
    } <= payload.keys()
    assert payload["schema_version"] >= 2
    assert isinstance(payload["coverage"], list)
