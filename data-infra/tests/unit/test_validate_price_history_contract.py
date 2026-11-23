from mvp_pipeline.validate_price_history_contract import (
    aggregate_month_reports,
    validate_source_rows,
)


def make_row(**overrides):
    row = {
        "exmn_ymd": "20260801",
        "item_cd": "211",
        "item_nm": "배추",
        "vrty_cd": "02",
        "vrty_nm": "여름(고랭지)",
        "grd_cd": "04",
        "grd_nm": "상품",
        "sgg_cd": "1101",
        "sgg_nm": "서울",
        "mrkt_cd": "0110211",
        "mrkt_nm": "가락도매",
        "unit": "kg",
        "unit_sz": "1",
        "se_cd": "01",
        "exmn_dd_prc": "3000",
        "exmn_dd_cnvs_prc": "3000",
    }
    row.update(overrides)
    return row


def validate(source, rows):
    return validate_source_rows(
        source=source,
        rows=rows,
        expected_start="20260801",
        expected_end="20260831",
        item_codes={"211"},
        city_codes={"1101"},
        variety_index={(source, "211", "02"): {}},
        variety_exclusion_index={},
        wholesale_market_index={"0110211": {}},
    )


def test_validate_source_rows_counts_exact_duplicate():
    row = make_row()

    report = validate("retail", [row, row.copy()])

    assert report["contract_scope_rows"] == 2
    assert report["exact_duplicate_rows"] == 1
    assert report["conflicting_business_key_count"] == 0


def test_validate_source_rows_reports_unmapped_variety_and_market():
    unmapped_variety = make_row(vrty_cd="88", vrty_nm="새품종")
    unmapped_market = make_row(mrkt_cd="9999999", mrkt_nm="새시장")

    variety_report = validate("wholesale", [unmapped_variety])
    market_report = validate("wholesale", [unmapped_market])

    assert variety_report["unmapped_varieties"][0]["variety_cd"] == "88"
    assert market_report["unmapped_markets"][0]["market_cd"] == "9999999"


def test_aggregate_month_reports_sums_counts():
    source_report = validate("retail", [make_row()])
    wholesale_report = validate("wholesale", [make_row(se_cd="02")])

    aggregate = aggregate_month_reports(
        [
            {"retail": source_report, "wholesale": wholesale_report},
            {"retail": source_report, "wholesale": wholesale_report},
        ]
    )

    assert aggregate["source_totals"]["retail"]["input_rows"] == 2
    assert aggregate["source_totals"]["wholesale"]["input_rows"] == 2
