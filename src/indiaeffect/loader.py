"""Parameterized idempotent loading and durable run logging."""
from __future__ import annotations
import json

from sqlalchemy import Connection, Engine, text

from indiaeffect.models import Series
from indiaeffect.state_models import StateGSDPBatch
from indiaeffect.state_loader import load_state_batch


class PostgresStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def start_run(self, dataset: str) -> int:
        # Commit before HTTP work so an interrupted process leaves a visible run.
        with self.engine.begin() as connection:
            return connection.execute(text("""
                INSERT INTO pipeline_runs (dataset) VALUES (:dataset) RETURNING run_id
            """), {"dataset": dataset}).scalar_one()

    def fail_run(self, run_id: int, reason: str) -> None:
        with self.engine.begin() as connection:
            connection.execute(text("""
                UPDATE pipeline_runs SET status='failed', finished_at=clock_timestamp(),
                    rows_loaded=0, rows_processed=0, error_message=:reason
                WHERE run_id=:run_id AND status='running'
            """), {"run_id": run_id, "reason": reason})

    def load(self, run_id: int, series: list[Series], warnings: tuple[str, ...]) -> tuple[int, int]:
        processed = sum(len(item.observations) for item in series)
        with self.engine.begin() as connection:
            # Serialize concurrent attempts for the same dataset. Values stay bound.
            dataset = connection.execute(text("SELECT dataset FROM pipeline_runs WHERE run_id=:id AND status='running'"),
                                         {"id": run_id}).scalar_one()
            connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:dataset, 0))"), {"dataset": dataset})
            loaded = sum(self._load_series(connection, item) for item in series)
            connection.execute(text("""
                UPDATE pipeline_runs SET status='success', finished_at=clock_timestamp(),
                    rows_loaded=:loaded, rows_processed=:processed, warnings=CAST(:warnings AS jsonb)
                WHERE run_id=:id AND status='running'
            """), {"id": run_id, "loaded": loaded, "processed": processed, "warnings": json.dumps(warnings)})
        # Observation writes and the success row commit together.
        return processed, loaded

    def load_gsdp(self, run_id: int, batch: StateGSDPBatch, warnings: tuple[str, ...]) -> tuple[int, int]:
        return load_state_batch(self.engine, run_id, batch, warnings)

    @staticmethod
    def _load_series(connection: Connection, series: Series) -> int:
        metadata = {key: getattr(series, key) for key in (
            "code", "name", "frequency", "unit", "source", "source_series_code", "definition")}
        connection.execute(text("""
            INSERT INTO indicators (code,name,frequency,unit,source,source_series_code,definition)
            VALUES (:code,:name,:frequency,:unit,:source,:source_series_code,:definition)
            ON CONFLICT (code) DO UPDATE SET name=EXCLUDED.name,
                definition=EXCLUDED.definition
            WHERE (indicators.name,indicators.definition)
                IS DISTINCT FROM (EXCLUDED.name,EXCLUDED.definition)
        """), metadata)
        row = connection.execute(text("""
            SELECT indicator_id,frequency,unit,source,source_series_code
            FROM indicators WHERE code=:code
        """), {"code": series.code}).one()
        if tuple(row[1:]) != (series.frequency, series.unit, series.source, series.source_series_code):
            from indiaeffect.models import DataError
            raise DataError("Existing indicator identity conflicts with the source contract")
        parameters = [{"id": row.indicator_id, "period": item.period_start, "value": item.value}
                      for item in series.observations]
        changed = 0
        # psycopg pipeline/executemany batches avoid one network round-trip per day.
        statement = text("""
            INSERT INTO indicator_observations AS existing (indicator_id,period_start,value)
            VALUES (:id,:period,:value)
            ON CONFLICT (indicator_id,period_start) DO UPDATE SET value=EXCLUDED.value
            WHERE existing.value IS DISTINCT FROM EXCLUDED.value
        """)
        for offset in range(0, len(parameters), 1000):
            result = connection.execute(statement, parameters[offset:offset + 1000])
            changed += result.rowcount
        return changed
