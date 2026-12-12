"""Synthetic analytics-view results for offline dashboard tests (not real data)."""
from __future__ import annotations
from datetime import date
import pandas as pd

CPI_OLD = "cpi_inflation_yoy_base_2012_current"
CPI_NEW = "cpi_inflation_yoy_base_2024_current"
GDP_MAIN = "gdp_growth_yoy_mospi_base_2022_23"


def sample_frames():
    now = pd.Timestamp.now(tz="UTC")
    cpi = pd.DataFrame([
        dict(series_code=CPI_OLD,name="CPI base 2012 · Current",base_year="2012",series_segment="current",source="MoSPI",
             observation_date=date(2014,m,1),inflation_yoy_pct=5.0,rolling_12m_avg_pct=None) for m in (1,2,4)
    ] + [dict(series_code=CPI_NEW,name="CPI base 2024 · Current",base_year="2024",series_segment="current",source="MoSPI",
              observation_date=date(2026,m,1),inflation_yoy_pct=4.0,rolling_12m_avg_pct=None) for m in (1,2)])
    gdp = pd.DataFrame([
        dict(series_code=code,name=name,base_year=base,series_kind=kind,source=source,observation_date=date(2026,m,1),gdp_yoy_growth_pct=6.0)
        for code,name,base,kind,source in ((GDP_MAIN,"MoSPI GDP base 2022–23","2022-23","mospi","MoSPI"),
             ("gdp_growth_yoy_fred","FRED IMF reference",None,"fred_reference","FRED/IMF")) for m in (1,4,7)
    ])
    latest = pd.DataFrame([
        dict(series_code=code,name=name,latest_value=value,period_over_period_change=delta,unit=unit,source=source,
             observation_date=date(2026,7,1))
        for code,name,value,delta,unit,source in (
            (CPI_NEW,"CPI base 2024 · Current",4.0,0.1,"percent","MoSPI"),
            (GDP_MAIN,"MoSPI GDP base 2022–23",6.0,-0.2,"percent","MoSPI"),
            ("rbi_repo_rate","RBI repo rate",5.0,None,"percent","BIS/RBI"),
            ("usd_inr","USD/INR",80.0,0.3,"INR per USD","FRED/Federal Reserve"))
    ])
    monetary = pd.DataFrame([dict(month_start=date(2024,m,1),repo_rate_pct=8.0,repo_observation_date=date(2024,m,25),
        bond_10y_yield_pct=9.0,bond_10y_minus_repo_pp=1.0,bond_source="FRED/OECD",bond_last_updated_at=now,
        repo_observation_count=20,usd_inr_monthly_avg=60.0,usd_inr_yoy_pct=None if m==1 else 2.0,
        fx_observation_count=20,fx_last_observation_date=date(2024,m,25),cpi_series_code=CPI_OLD,
        cpi_base_year="2012",cpi_series_segment="current",cpi_inflation_yoy_pct=5.0,real_policy_rate_pct=3.0,is_current_month=False)
        for m in (1,2,4)])
    health = pd.DataFrame([dict(dataset=dataset,latest_run_status="success",latest_run_started_at=now,
        latest_run_finished_at=now,last_successful_run_at=now,rows_processed=10,rows_loaded=0,duration_seconds=1.5,
        warnings=["Source stale: latest observation is older than policy"] if dataset=="repo" else [],error_message=None)
        for dataset in ("cpi","gdp","repo","fx","bond","cpi_components","iip")])
    components = pd.DataFrame([dict(series_code=f"cpi_component_food_inflation_yoy_base_{base}_current",name=f"Food · CPI {base}",base_year=base,series_segment="current",component="food",source="MoSPI",observation_date=date(2026,m,1),inflation_yoy_pct=float(m)) for base in ("2012","2024") for m in (1,2)])
    iip = pd.DataFrame([dict(series_code=f"iip_growth_yoy_general_base_{base}",name=f"IIP General {base}",base_year=base.replace("_","-"),sector="general",source="MoSPI",observation_date=date(2026,m,1),iip_yoy_growth_pct=float(m)) for base in ("2011_12","2022_23") for m in (1,2)])
    return dict(latest=latest,cpi=cpi,gdp=gdp,monetary=monetary,health=health,components=components,iip=iip)
