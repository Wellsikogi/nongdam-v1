import json
from datetime import date

from mvp_pipeline.validate_auction_bronze_history import validate_history


def item_rows():
    return [
        {
            "item_code": "CABBAGE",
            "auction_lclsf_cd": "10",
            "auction_mclsf_cd": "01",
        }
    ]


def write_partition(root, *, market="110001", row_market="110001"):
    path = root / "year=2022" / "month=01" / f"market={market}" / "item=CABBAGE.json"
    path.parent.mkdir(parents=True)
    payload = {
        "metadata": {
            "request_start_date": "2022-01-01",
            "request_end_date": "2022-01-31",
            "market_code": market,
            "item_code": "CABBAGE",
            "total_count": 1,
            "total_pages": 1,
            "api_request_count": 1,
        },
        "rows": [
            {
                "trd_clcln_ymd": "2022-01-10",
                "whsl_mrkt_cd": row_market,
                "gds_lclsf_cd": "10",
                "gds_mclsf_cd": "01",
                "unit_qty": "10.000",
                "qty": "2.000",
                "unit_tot_qty": "20.000",
                "scsbd_prc": "1000.000",
                "totprc": "2000.000",
                "plor_cd": "123456",
            }
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_validate_history_passes_complete_partition(tmp_path):
    write_partition(tmp_path)

    report = validate_history(
        input_root=tmp_path,
        start_month=date(2022, 1, 1),
        end_month=date(2022, 1, 1),
        item_rows=item_rows(),
        expected_market_count=1,
    )

    assert report["status"] == "PASS"
    assert report["file_count"] == 1
    assert report["row_count"] == 1
    assert report["validation_error_count"] == 0
    assert len(report["aggregate_sha256"]) == 64


def test_validate_history_rejects_row_market_mismatch(tmp_path):
    write_partition(tmp_path, row_market="210001")

    report = validate_history(
        input_root=tmp_path,
        start_month=date(2022, 1, 1),
        end_month=date(2022, 1, 1),
        item_rows=item_rows(),
        expected_market_count=1,
    )

    assert report["status"] == "FAIL"
    assert any(
        "행 시장코드 불일치" in error for error in report["validation_error_samples"]
    )


def test_validate_history_detects_missing_partition(tmp_path):
    report = validate_history(
        input_root=tmp_path,
        start_month=date(2022, 1, 1),
        end_month=date(2022, 1, 1),
        item_rows=item_rows(),
        expected_market_count=1,
    )

    assert report["status"] == "FAIL"
    assert any(
        "월 파티션 수 불일치" in error for error in report["validation_error_samples"]
    )
