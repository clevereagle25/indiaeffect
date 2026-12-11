"""Offline source-contract, date, growth, validation, and orchestration tests."""
from dataclasses import replace
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
import requests

from indiaeffect.models import DataError, Observation, Series
from indiaeffect.pipeline import run_dataset
from indiaeffect.sources import cpi, fx, gdp, repo
from indiaeffect.sources.common import csv_records, iso_date, mospi_records, number
from indiaeffect.validation import validate

AS_OF = date(2026, 12, 11)


def sample(dataset="cpi"):
    frequency = {"cpi": "monthly", "gdp": "quarterly", "repo": "daily", "fx": "daily"}[dataset]
    return Series("synthetic", "Synthetic", frequency, "percent", "test", "synthetic", "Test only",
                  (Observation(date(2012, 1, 1), Decimal("5")),), date(2012, 1, 1))


@pytest.mark.parametrize("value", [None, "", "NA", "NaN", "Infinity", "wrong", True])
def test_bad_numeric_fields_rejected(value):
    with pytest.raises(DataError):
        number(value, "test")


@pytest.mark.parametrize("value", [None, "", "2012Q1", "2012-02-30", "20120101"])
def test_bad_dates_rejected(value):
    with pytest.raises(DataError):
        iso_date(value)


@pytest.mark.parametrize("quarter,expected", [("Q1", date(2012, 4, 1)), ("Q4", date(2013, 1, 1))])
def test_fiscal_quarter_mapping(quarter, expected):
    assert gdp.fiscal_date("2012-13", quarter) == expected


def test_inconsistent_fiscal_year_rejected():
    with pytest.raises(DataError):
        gdp.fiscal_date("2012-14", "Q1")


def test_gdp_matches_previous_year_and_does_not_annualize():
    levels = [Observation(date(y, m, 1), Decimal(value)) for y, m, value in [
        (2011, 1, 100), (2011, 4, 200), (2011, 7, 300), (2011, 10, 400),
        (2012, 1, 110), (2012, 4, 220)]]
    result = gdp.yoy(list(reversed(levels)))
    assert [r.value for r in result] == [Decimal("10.0"), Decimal("10.0")]


@pytest.mark.parametrize("problem", ["duplicate", "gap", "zero"])
def test_gdp_rejects_bad_level_history(problem):
    levels = [Observation(date(2011 + i // 4, 1 + (i % 4)*3, 1), Decimal("100")) for i in range(8)]
    if problem == "duplicate":
        levels.append(levels[0])
    elif problem == "gap":
        levels.pop(2)
    else:
        levels[0] = replace(levels[0], value=Decimal("0"))
    with pytest.raises(DataError):
        gdp.yoy(levels)


def test_mospi_gdp_cannot_mix_bases():
    row = {"base_year": "2022-23", "indicator": "Gross Domestic Product", "frequency": "Quarterly", "unit": "₹ Crore"}
    with pytest.raises(DataError, match="base"):
        gdp.transform_mospi([row], "2011-12")


def test_cpi_exact_headline_selection_and_status():
    row = {"baseyear": "2012", "year": 2012, "month": "January", "state": "All India", "sector": "Combined",
           "group": "General", "subgroup": "General-Overall", "inflation": "6.26", "status": "F"}
    result = cpi.transform([row], "2012", AS_OF, "back")
    assert result.observations == (Observation(date(2012, 1, 1), Decimal("6.26")),)
    for field, bad in (("state", "Other"), ("group", "Food"), ("status", "UNKNOWN"), ("month", None)):
        with pytest.raises(DataError):
            cpi.transform([{**row, field: bad}], "2012", AS_OF)


def test_cpi_bases_have_distinct_identity():
    assert cpi.transform([], "2012", AS_OF).code != cpi.transform([], "2024", AS_OF).code


def test_fred_daily_missing_values_are_not_zero_filled():
    result = fx.transform([{"observation_date": "2012-01-03", "DEXINUS": "53.11"},
                           {"observation_date": "2012-01-04", "DEXINUS": "."}])
    assert len(result.observations) == 1
    with pytest.raises(DataError, match="date"):
        fx.transform([{"observation_date": None, "DEXINUS": "."}])


def test_bis_missing_status_is_required_to_omit_missing_value():
    row = {"TIME_PERIOD": "2012-01-02", "OBS_VALUE": "NaN", "OBS_STATUS": "M", "FREQ": "D", "REF_AREA": "IN", "UNIT_MEASURE": "368", "UNIT_MULT": "0"}
    assert repo.transform([row]).observations == ()
    with pytest.raises(DataError):
        repo.transform([{**row, "OBS_STATUS": "A"}])
    with pytest.raises(DataError):
        repo.transform([{**row, "UNIT_MULT": "2"}])


@pytest.mark.parametrize("transform,rows", [
    (fx.transform, [{"observation_date": "2012-01-03", "DEXINUS": "53"}]*2),
    (repo.transform, [{"TIME_PERIOD": "2012-01-02", "OBS_VALUE": "5", "OBS_STATUS": "A", "FREQ": "D", "REF_AREA": "IN", "UNIT_MEASURE": "368", "UNIT_MULT": "0"}]*2),
])
def test_daily_source_duplicates_rejected(transform, rows):
    with pytest.raises(DataError, match="duplicate"):
        transform(rows)


def response(payload):
    result = MagicMock()
    result.json.return_value = payload
    return result


def test_mospi_pagination_reads_all_records():
    client = MagicMock()
    client.get.side_effect = [response({"statusCode": True, "data": [{"year": 2012}], "meta_data": {"page": 1,"totalPages": 2,"totalRecords": 2}}),
                              response({"statusCode": True, "data": [{"year": 2013}], "meta_data": {"page": 2,"totalPages": 2,"totalRecords": 2}})]
    assert len(mospi_records(client, cpi.URL, {"limit": 10})) == 2
    assert client.get.call_args.args[1]["page"] == 2


@pytest.mark.parametrize("payload", [
    {"statusCode": False}, {"statusCode": True, "data": []},
    {"statusCode": True, "data": [{}]},
    {"statusCode": True, "data": [{}], "meta_data": {"page": 1, "totalPages": 1,"totalRecords": 2}},
])
def test_bad_mospi_envelope_rejected(payload):
    client = MagicMock(); client.get.return_value = response(payload)
    with pytest.raises(DataError):
        mospi_records(client, cpi.URL, {})


def test_csv_schema_drift_rejected():
    with pytest.raises(DataError, match="columns"):
        csv_records(MagicMock(text="wrong,value\n1,2\n"), {"observation_date", "DEXINUS"})


@pytest.mark.parametrize("dataset,bad_value", [("cpi", "51"), ("cpi", "-21"), ("gdp", "61"), ("gdp", "-51"), ("repo", "-1"), ("repo", "31"), ("fx", "0"), ("fx", "201")])
def test_indicator_specific_bounds(dataset, bad_value):
    item = sample(dataset)
    with pytest.raises(DataError, match="bounds"):
        validate(dataset, [replace(item, observations=(replace(item.observations[0], value=Decimal(bad_value)),))], AS_OF)


@pytest.mark.parametrize("problem", ["null_date", "null_value", "duplicate", "gap", "future", "missing_start", "frequency"])
def test_validation_rejects_malformed_dataset(problem):
    item = sample(); obs = item.observations[0]
    rows = {"null_date": (replace(obs, period_start=None),), "null_value": (replace(obs, value=None),),
            "duplicate": (obs, obs), "gap": (obs, replace(obs, period_start=date(2012, 3, 1))),
            "future": (obs, replace(obs, period_start=date(2099, 1, 1))),
            "missing_start": (replace(obs, period_start=date(2012, 2, 1)),),
            "frequency": (replace(obs, period_start=date(2012, 1, 2)),)}[problem]
    with pytest.raises(DataError):
        validate("cpi", [replace(item, observations=rows)], AS_OF)


def test_gap_and_staleness_warnings_are_not_hard_failures():
    item = sample("repo"); obs = item.observations[0]
    warnings = validate("repo", [replace(item, observations=(obs, replace(obs, period_start=date(2012, 1, 10))))], AS_OF)
    assert any("gaps" in w for w in warnings)
    assert any("stale" in w for w in warnings)


def test_validation_failure_blocks_store_load_and_records_reason():
    store = MagicMock(); store.start_run.return_value = 12
    item = sample(); item = replace(item, observations=(replace(item.observations[0], value=Decimal("999")),))
    result = run_dataset("cpi", store, MagicMock(), AS_OF, lambda *_: [item])
    assert result.status == "failed" and result.rows_loaded == 0
    store.load.assert_not_called()
    assert "bounds" in store.fail_run.call_args.args[1]


def test_success_passes_warnings_to_store():
    store = MagicMock(); store.start_run.return_value = 12; store.load.return_value = (1, 1)
    result = run_dataset("cpi", store, MagicMock(), AS_OF, lambda *_: [sample()])
    assert result.status == "success" and result.warnings
    assert store.load.call_args.args[2] == result.warnings
    store.fail_run.assert_not_called()


def test_provider_error_does_not_leak_request_details(caplog):
    store = MagicMock(); store.start_run.return_value = 12
    def fail(*_):
        raise requests.ConnectionError("password=private-secret")
    result = run_dataset("cpi", store, MagicMock(), AS_OF, fail)
    assert result.status == "failed"
    assert "private-secret" not in caplog.text
    assert "private-secret" not in store.fail_run.call_args.args[1]


def test_cpi_only_explicit_source_marked_missing_months_are_omitted():
    row = {"baseyear": "2012", "year": 2020, "month": "April", "state": "All India", "sector": "Combined",
           "group": "General", "subgroup": "General-Overall", "inflation": None, "status": "F*"}
    item = cpi.transform([row], "2012", AS_OF)
    assert not item.observations
    for field, value in (("month", "June"), ("status", "F")):
        with pytest.raises(DataError):
            cpi.transform([{**row, field: value}], "2012", AS_OF)


def test_known_missing_periods_are_warned_and_unexpected_gaps_still_fail():
    item = sample()
    rows = tuple(Observation(date(2020, m, 1), Decimal("5")) for m in (3, 6))
    item = replace(item, observations=rows, expected_start=date(2020, 3, 1),
                   known_missing_periods=(date(2020, 4, 1), date(2020, 5, 1)))
    assert any("unavailable" in warning for warning in validate("cpi", [item], AS_OF))
    with pytest.raises(DataError, match="gap"):
        validate("cpi", [replace(item, known_missing_periods=())], AS_OF)


@pytest.mark.parametrize('age,stale',[(14,False),(74,False),(75,False),(76,True)])
def test_repo_staleness_uses_75_day_boundary(age,stale):
    from datetime import timedelta
    latest=AS_OF-timedelta(days=age)
    item=sample('repo')
    item=replace(item,expected_start=latest,observations=(replace(item.observations[0],period_start=latest),))
    warnings=validate('repo',[item],AS_OF)
    assert any('stale' in message for message in warnings)==stale
