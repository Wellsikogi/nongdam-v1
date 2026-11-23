from datetime import date

from mvp_pipeline.common import write_json
from mvp_pipeline.validate_short_forecast_team_bronze import validate_team_roots


def complete_manifest(root, issue_text):
    write_json(root / f"issue={issue_text}" / "manifest.json", {"status": "PASS"})


def fake_artifacts(sha256):
    variables = ("TMP", "PCP", "TMN", "TMX")
    return [
        {
            "relative_path": f"issue=2023080108/artifact_{index:03d}.txt",
            "byte_size": 10,
            "sha256": sha256,
            "variable": variables[index % len(variables)],
            "horizon_day": index % 3 + 1,
            "all_zero_temperature_grid": False,
        }
        for index in range(150)
    ]


def test_selects_one_copy_when_duplicate_issue_contents_match(tmp_path, monkeypatch):
    first = tmp_path / "first"
    second = tmp_path / "second"
    for root in (first, second):
        complete_manifest(root, "2023080108")

    monkeypatch.setattr(
        "mvp_pipeline.validate_short_forecast_team_bronze.validate_issue",
        lambda root, issue_at, errors: fake_artifacts("a" * 64),
    )

    report = validate_team_roots([first, second], date(2023, 8, 1), date(2023, 8, 1), 8)

    assert report["status"] == "PASS"
    assert report["selected_issue_count"] == 1
    assert report["validated_artifact_count"] == 150
    assert report["identical_duplicate_issue_count"] == 1
    assert report["selected_issues"][0]["input_root_index"] == 0


def test_fails_when_duplicate_issue_contents_differ(tmp_path, monkeypatch):
    first = tmp_path / "first"
    second = tmp_path / "second"
    for root in (first, second):
        complete_manifest(root, "2023080108")

    monkeypatch.setattr(
        "mvp_pipeline.validate_short_forecast_team_bronze.validate_issue",
        lambda root, issue_at, errors: fake_artifacts(
            ("a" if root == first else "b") * 64
        ),
    )

    report = validate_team_roots([first, second], date(2023, 8, 1), date(2023, 8, 1), 8)

    assert report["status"] == "FAIL"
    assert report["conflicting_duplicate_issue_count"] == 1
    assert report["selected_issue_count"] == 0


def test_allows_missing_issue_only_in_partial_mode(tmp_path):
    report = validate_team_roots(
        [tmp_path],
        date(2023, 8, 1),
        date(2023, 8, 1),
        8,
        allow_incomplete=True,
    )

    assert report["status"] == "PASS_PARTIAL"
    assert report["incomplete_issue_count"] == 1
    assert report["error_count"] == 0
