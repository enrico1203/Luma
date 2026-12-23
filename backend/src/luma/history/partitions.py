"""Partizioni settimanali di history_raw.

Ogni settimana (da lunedì, UTC) sta in una tabella sua. Le ricerche per periodo
leggono solo le settimane che servono e, scaduta la conservazione, si toglie
l'intera tabella invece di cancellare le righe una per una.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import TextClause, text

WEEK = timedelta(days=7)
PREFIX = "history_raw_"

LIST_PARTITIONS = text(
    "SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid "
    "WHERE i.inhparent = 'history_raw'::regclass"
)


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def week_of(ts: float) -> date:
    return week_start(datetime.fromtimestamp(ts, UTC).date())


def partition_name(week: date) -> str:
    return f"{PREFIX}{week:%Y%m%d}"


def week_of_partition(name: str) -> date:
    return datetime.strptime(name.removeprefix(PREFIX), "%Y%m%d").date()


def create_partition(week: date) -> TextClause:
    return text(
        f"CREATE TABLE IF NOT EXISTS {partition_name(week)} PARTITION OF history_raw "
        f"FOR VALUES FROM ('{week}T00:00:00Z') TO ('{week + WEEK}T00:00:00Z')"
    )


def drop_partition(name: str) -> TextClause:
    return text(f"DROP TABLE {partition_name(week_of_partition(name))}")
