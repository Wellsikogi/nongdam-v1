from dags.catchup_day_processing import (
    bronze_branch_targets,
    catchup_day_processing,
    catchup_paths,
    processing_branch_target,
)


class FakeClient:
    def __init__(self, paths):
        self.paths = set(paths)

    def exists(self, path):
        return path in self.paths


def test_catchup_day_processing_dag_is_created():
    assert catchup_day_processing().dag_id == "nongdam_catchup_day_processing"


def test_catchup_paths_use_previous_day_for_observed_sources():
    paths = catchup_paths("2026-08-02", "/nongdam/prod")

    assert paths["observation_date"] == "2026-08-01"
    assert paths["auction_trading_day"]
    assert not paths["price_survey_day"]
    assert not any(
        "/bronze/prices/" in path for path in paths["daily_bronze_manifests"]
    )
    assert paths["d3_bronze_manifest"].endswith(
        "/short_forecast/issue=2026080223/_upload_manifest.json"
    )


def test_catchup_paths_require_price_bronze_for_weekday_observation():
    paths = catchup_paths("2026-08-01", "/nongdam/prod")

    assert paths["price_survey_day"]
    assert paths["daily_bronze_manifests"][0].endswith(
        "/bronze/prices/date=2026-07-31/_upload_manifest.json"
    )


def test_catchup_paths_do_not_require_auction_on_sunday():
    paths = catchup_paths("2026-08-03", "/nongdam/prod")

    assert not paths["auction_trading_day"]
    assert not any(
        "/bronze/auction/" in path for path in paths["daily_bronze_manifests"]
    )


def test_catchup_dag_has_explicit_non_trading_auction_branch():
    assert "auction_not_trading_day" in catchup_day_processing().task_ids


def test_bronze_branch_selects_only_missing_collection_groups():
    paths = catchup_paths("2026-08-02", "/nongdam/prod")

    assert bronze_branch_targets(FakeClient([]), paths) == [
        "collect_daily_bronze",
        "collect_d3_bronze",
    ]
    assert bronze_branch_targets(
        FakeClient(paths["daily_bronze_manifests"]), paths
    ) == ["collect_d3_bronze"]


def test_bronze_branch_skips_when_all_manifests_exist():
    paths = catchup_paths("2026-08-02", "/nongdam/prod")
    existing = paths["daily_bronze_manifests"] + [paths["d3_bronze_manifest"]]

    assert bronze_branch_targets(FakeClient(existing), paths) == [
        "bronze_already_complete"
    ]


def test_processing_branch_skips_only_when_all_final_manifests_exist():
    manifests = ["/one", "/two"]

    assert (
        processing_branch_target(FakeClient(manifests), manifests, "run", "skip")
        == "skip"
    )
    assert (
        processing_branch_target(FakeClient(["/one"]), manifests, "run", "skip")
        == "run"
    )


def test_catchup_dag_has_explicit_non_survey_price_branch():
    assert "price_not_survey_day" in catchup_day_processing().task_ids
