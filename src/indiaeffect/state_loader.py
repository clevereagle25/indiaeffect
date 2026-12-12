"""Atomic regional snapshot upserts and shared pipeline run completion."""
from __future__ import annotations

from dataclasses import asdict
import json
from sqlalchemy import Engine, text
from indiaeffect.models import DataError
from indiaeffect.state_models import StateGSDPBatch


def load_state_batch(engine: Engine, run_id: int, batch: StateGSDPBatch,
                     warnings: tuple[str, ...]) -> tuple[int, int]:
    processed = len(batch.states) + len(batch.national)
    with engine.begin() as connection:
        dataset = connection.execute(text("SELECT dataset FROM pipeline_runs WHERE run_id=:id AND status='running'"), {"id": run_id}).scalar_one()
        if dataset != "gsdp":
            raise DataError("Regional loader requires a GSDP pipeline run")
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:dataset,0))"), {"dataset": dataset})
        metadata = {row.state_code: row.state_name for row in batch.states}
        connection.execute(text("""INSERT INTO gsdp_states (state_code,state_name) VALUES (:state_code,:state_name)
            ON CONFLICT (state_code) DO NOTHING"""), [{"state_code": code, "state_name": name} for code,name in metadata.items()])
        identities = dict(connection.execute(text("SELECT state_code,state_name FROM gsdp_states")).all())
        if any(identities[code] != name for code,name in metadata.items()):
            raise DataError("Existing GSDP state identity conflicts with verified source mapping")
        series = {(row.state_code,row.base_year,row.series_segment,row.unit) for row in batch.states}
        connection.execute(text("""INSERT INTO gsdp_series (state_code,base_year,series_segment,unit)
            VALUES (:code,:base,:segment,:unit) ON CONFLICT (state_code,base_year,series_segment,unit) DO NOTHING"""),
            [dict(zip(("code","base","segment","unit"), key)) for key in sorted(series)])
        lookup = {}
        for row in connection.execute(text("SELECT * FROM gsdp_series")).mappings():
            key = (row['state_code'],row['base_year'],row['series_segment'],row['unit'])
            if key in series and (row['source'] != 'MoSPI NAS' or row['source_indicator_code'] != 23):
                raise DataError("Existing GSDP series source identity conflicts with contract")
            lookup[key] = row['gsdp_series_id']
        parameters = [{"id": lookup[(row.state_code,row.base_year,row.series_segment,row.unit)],
            "year": row.fiscal_year_start, "value": row.constant_price,
            "status": "unavailable" if row.constant_price is None else "published", "estimate": row.estimate_status}
            for row in batch.states]
        result = connection.execute(text("""INSERT INTO gsdp_observations AS existing
            (gsdp_series_id,fiscal_year_start,constant_price,source_status,estimate_status)
            VALUES (:id,:year,:value,:status,:estimate)
            ON CONFLICT (gsdp_series_id,fiscal_year_start) DO UPDATE SET
                constant_price=EXCLUDED.constant_price,source_status=EXCLUDED.source_status,estimate_status=EXCLUDED.estimate_status
            WHERE (existing.constant_price,existing.source_status,existing.estimate_status)
                IS DISTINCT FROM (EXCLUDED.constant_price,EXCLUDED.source_status,EXCLUDED.estimate_status)"""), parameters)
        loaded = result.rowcount
        accepted = {(row.base_year,row.series_segment,row.unit,row.fiscal_year_start) for row in batch.national}
        previous = set(connection.execute(text("SELECT base_year,series_segment,unit,fiscal_year_start FROM gsdp_national_comparators")).all())
        if not previous <= accepted:
            raise DataError("Previously accepted national Final Estimates missing from current response; verify source before replacing snapshot")
        if batch.national:
            result = connection.execute(text("""INSERT INTO gsdp_national_comparators AS existing
                (base_year,series_segment,unit,fiscal_year_start,constant_price,revision)
                VALUES (:base_year,:series_segment,:unit,:fiscal_year_start,:constant_price,:revision)
                ON CONFLICT (base_year,series_segment,unit,fiscal_year_start) DO UPDATE SET
                    constant_price=EXCLUDED.constant_price,revision=EXCLUDED.revision
                WHERE (existing.constant_price,existing.revision) IS DISTINCT FROM (EXCLUDED.constant_price,EXCLUDED.revision)"""),
                [asdict(row) for row in batch.national])
            loaded += result.rowcount
        connection.execute(text("""UPDATE pipeline_runs SET status='success',finished_at=clock_timestamp(),
            rows_processed=:processed,rows_loaded=:loaded,warnings=CAST(:warnings AS jsonb)
            WHERE run_id=:id AND status='running'"""),
            {"processed":processed,"loaded":loaded,"warnings":json.dumps(warnings),"id":run_id})
    return processed, loaded
