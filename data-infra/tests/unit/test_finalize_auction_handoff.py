import json
from datetime import date, datetime

from mvp_pipeline.finalize_auction_handoff import inspect_report, iter_months


def test_iter_months_includes_both_ends():
    assert list(iter_months(date(2023, 12, 1), date(2024, 2, 1))) == [
        date(2023, 12, 1),
        date(2024, 1, 1),
        date(2024, 2, 1),
    ]


def test_inspect_report_requires_new_complete_pass(tmp_path):
    path = tmp_path / "report.json"
    path.write_text(
        json.dumps(
            {
                "pipeline_processed_at": "2026-09-01T11:30:00+09:00",
                "status": "PASS",
                "incomplete_item_month_count": 0,
                "validation_errors": {"duplicate_key_count": 0},
            }
        ),
        encoding="utf-8",
    )

    assert inspect_report(
        path,
        datetime.fromisoformat("2026-09-01T11:25:00+09:00"),
    ) == ("READY", "pass")


def test_inspect_report_rejects_incomplete_month(tmp_path):
    path = tmp_path / "report.json"
    path.write_text(
        json.dumps(
            {
                "pipeline_processed_at": "2026-09-01T11:30:00+09:00",
                "status": "PASS_WITH_WARNINGS",
                "incomplete_item_month_count": 1,
                "validation_errors": {},
            }
        ),
        encoding="utf-8",
    )

    status, reason = inspect_report(
        path,
        datetime.fromisoformat("2026-09-01T11:25:00+09:00"),
    )
    assert status == "FAILED"
    assert "incomplete_item_month_count" in reason


def test_inspect_report_allows_explicit_provisional_incomplete_month(tmp_path):
    path = tmp_path / "report.json"
    path.write_text(
        json.dumps(
            {
                "pipeline_processed_at": "2026-09-01T11:30:00+09:00",
                "status": "PASS_WITH_WARNINGS",
                "incomplete_item_month_count": 1,
                "validation_errors": {},
            }
        ),
        encoding="utf-8",
    )

    assert inspect_report(
        path,
        datetime.fromisoformat("2026-09-01T11:25:00+09:00"),
        allow_incomplete=True,
    ) == ("READY_WITH_WARNINGS", "incomplete_item_month_count:1")
