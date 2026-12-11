"""FRED transport selection, pagination, missing markers, retries and key safety."""
import logging
from datetime import date
from unittest.mock import MagicMock

import pytest
import requests

from indiaeffect.models import DataError
from indiaeffect.sources import fred,fx,gdp
from indiaeffect.sources.common import BoundedFredRetry,HttpClient


@pytest.fixture(autouse=True)
def no_ambient_key(monkeypatch):
    monkeypatch.setenv('FRED_API_KEY','')


def response(rows,count=None,offset=0,limit=10000):
    result=MagicMock()
    result.json.return_value={'observations':rows,'count':len(rows) if count is None else count,'offset':offset,'limit':limit}
    return result


def test_json_selected_and_normalized_with_key(monkeypatch):
    monkeypatch.setenv('FRED_API_KEY','private-key')
    client=MagicMock();client.get.return_value=response([{'date':'2012-01-03','value':'53.11'},{'date':'2012-01-04','value':'.'}])
    rows=fred.fetch_records(client,'DEXINUS','2012-01-01')
    assert rows==[{'observation_date':'2012-01-03','DEXINUS':'53.11'},{'observation_date':'2012-01-04','DEXINUS':'.'}]
    assert len(fx.transform(rows).observations)==1
    args=client.get.call_args
    assert args.args[0]==fred.API_URL and args.args[1]['api_key']=='private-key'
    assert args.args[1]['observation_start']=='2012-01-01'
    assert args.kwargs['timeout']==(5,20)


def test_missing_key_uses_existing_csv_download():
    client=MagicMock();client.get.return_value.text='observation_date,DEXINUS\n2012-01-03,53.11\n'
    assert fred.fetch_records(client,'DEXINUS','2012-01-01')[0]['DEXINUS']=='53.11'
    assert client.get.call_args.args==(fred.CSV_URL,{'id':'DEXINUS','cosd':'2012-01-01'})
    assert client.get.call_args.kwargs['timeout']==fred.TIMEOUT


def test_pagination_collects_all_observations(monkeypatch):
    monkeypatch.setenv('FRED_API_KEY','private-key')
    client=MagicMock()
    client.get.side_effect=[response([{'date':'2012-01-03','value':'53'}],count=2,limit=1),
                            response([{'date':'2012-01-04','value':'54'}],count=2,offset=1,limit=1)]
    assert len(fred.fetch_records(client,'DEXINUS','2012-01-01'))==2
    assert client.get.call_args.args[1]['offset']==1


@pytest.mark.parametrize('payload',[
    {'error_code':400,'error_message':'private-key'},
    {'observations':[],'count':0,'offset':0,'limit':10000},
    {'observations':[{'date':'2012-01-03'}],'count':1,'offset':0,'limit':10000},
    {'observations':[{'date':'2012-01-03','value':'53'}],'count':'1','offset':0,'limit':10000},
    {'observations':[{'date':'2012-01-03','value':'53'}],'count':1,'offset':1,'limit':10000},
])
def test_malformed_api_response_never_falls_back_or_leaks(monkeypatch,payload):
    monkeypatch.setenv('FRED_API_KEY','private-key')
    client=MagicMock();client.get.return_value.json.return_value=payload
    with pytest.raises(DataError) as error:fred.fetch_records(client,'DEXINUS','2012-01-01')
    assert 'private-key' not in str(error.value)
    client.get.assert_called_once()
    assert client.get.call_args.args[0]==fred.API_URL


def test_changed_total_rejected(monkeypatch):
    monkeypatch.setenv('FRED_API_KEY','private-key')
    client=MagicMock();client.get.side_effect=[response([{'date':'2012-01-03','value':'53'}],count=2,limit=1),response([{'date':'2012-01-04','value':'54'}],count=3,offset=1,limit=1)]
    with pytest.raises(DataError,match='count'):fred.fetch_records(client,'DEXINUS','2012-01-01')


def test_nonjson_response_is_sanitized(monkeypatch):
    monkeypatch.setenv('FRED_API_KEY','private-key')
    client=MagicMock();client.get.return_value.json.side_effect=ValueError('private-key')
    with pytest.raises(DataError,match='non-JSON') as error:fred.fetch_records(client,'DEXINUS','2012-01-01')
    assert 'private-key' not in str(error.value)


def test_auth_failure_is_fast_and_sanitized(monkeypatch):
    monkeypatch.setenv('FRED_API_KEY','private-key')
    response=MagicMock(status_code=400)
    client=MagicMock();client.get.side_effect=requests.HTTPError('api_key=private-key',response=response)
    with pytest.raises(DataError,match='HTTP 400') as error:fred.fetch_records(client,'DEXINUS','2012-01-01')
    assert 'private-key' not in str(error.value)
    client.get.assert_called_once()


def test_fred_retries_are_bounded_and_not_applied_to_mospi(monkeypatch,caplog):
    client=HttpClient()
    try:
        policy=client.session.get_adapter(fred.API_URL).max_retries
        assert isinstance(policy,BoundedFredRetry) and policy.total==2 and policy.read==2
        assert 400 not in policy.status_forcelist and 401 not in policy.status_forcelist
        assert 429 in policy.status_forcelist and 503 in policy.status_forcelist
        assert policy.get_retry_after(MagicMock(headers={'Retry-After':'600'}))==10
        assert client.session.get_adapter('https://api.mospi.gov.in/').max_retries.total==3
        for name in ('urllib3.connectionpool','urllib3.util.retry'):
            with caplog.at_level(logging.DEBUG,logger=name):
                logging.getLogger(name).warning('Retrying /fred/series/observations?api_key=private-key&offset=0')
        assert 'private-key' not in caplog.text and '[REDACTED]' in caplog.text
    finally:client.close()


def test_custom_request_timeout_is_forwarded(monkeypatch):
    client=HttpClient();request=MagicMock(return_value=MagicMock())
    monkeypatch.setattr(client.session,'get',request)
    try:
        client.get(fred.API_URL,{'file_type':'json'},timeout=(5,20))
        assert request.call_args.kwargs['timeout']==(5,20)
    finally:client.close()


def test_both_extractors_use_shared_adapter_without_changing_gdp_transform(monkeypatch):
    fetch=MagicMock(return_value=[{'observation_date':'2012-01-03','DEXINUS':'53.11'}])
    monkeypatch.setattr(fx,'fetch_records',fetch)
    assert len(fx.extract(MagicMock(),date(2026,12,11)))==1
    assert fetch.call_args.args[1:]==('DEXINUS','2012-01-01')
    rows=[{'observation_date':date(2011+i//4,1+(i%4)*3,1).isoformat(),'NGDPRNSAXDCINQ':str(100+i)} for i in range(8)]
    fetch=MagicMock(return_value=rows)
    monkeypatch.setattr(gdp,'fetch_records',fetch)
    monkeypatch.setattr(gdp,'mospi_records',lambda *_:[])
    monkeypatch.setattr(gdp,'transform_mospi',lambda *_:'unchanged-mospi-transform')
    result=gdp.extract(MagicMock(),date(2026,12,11))
    assert result[:2]==['unchanged-mospi-transform']*2
    assert result[-1].code=='gdp_growth_yoy_fred' and len(result[-1].observations)==4
    assert fetch.call_args.args[1:]==('NGDPRNSAXDCINQ','2011-01-01')


def test_cli_dotenv_loads_key_and_preserves_exported_precedence(monkeypatch,tmp_path):
    from indiaeffect.config import load_settings
    env=tmp_path/'.env'
    env.write_text('DATABASE_URL=sqlite://\nFRED_API_KEY=file-key\nLOG_LEVEL=INFO\n')
    for name in ('DATABASE_URL','LOG_LEVEL','FRED_API_KEY'):
        monkeypatch.setenv(name,'')
        monkeypatch.delenv(name)
    load_settings(env)
    import os
    assert os.environ['FRED_API_KEY']=='file-key'
    monkeypatch.setenv('FRED_API_KEY','exported-key')
    load_settings(env)
    assert os.environ['FRED_API_KEY']=='exported-key'
