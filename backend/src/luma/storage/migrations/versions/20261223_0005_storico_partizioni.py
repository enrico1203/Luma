"""Storico: letture grezze in partizioni settimanali, con data vera

Revision ID: 0005
Revises: 0004
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from luma.history.partitions import create_partition, week_start

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.rename_table("history_raw", "history_raw_old")
    op.execute("ALTER TABLE history_raw_old RENAME CONSTRAINT pk_history_raw TO pk_history_raw_old")
    op.create_table(
        "history_raw",
        sa.Column("device_id", sa.String(length=64), nullable=False),
        sa.Column("metric", sa.String(length=32), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("device_id", "metric", "ts", name=op.f("pk_history_raw")),
        postgresql_partition_by="RANGE (ts)",
    )
    conn = op.get_bind()
    days = conn.execute(sa.text("SELECT DISTINCT (to_timestamp(ts) AT TIME ZONE 'UTC')::date FROM history_raw_old"))
    for week in sorted({week_start(day) for day in days.scalars()}):
        conn.execute(create_partition(week))
    op.execute(
        "INSERT INTO history_raw (device_id, metric, ts, value) "
        "SELECT device_id, metric, to_timestamp(ts), value FROM history_raw_old ON CONFLICT DO NOTHING"
    )
    op.drop_table("history_raw_old")


def downgrade() -> None:
    op.rename_table("history_raw", "history_raw_new")
    op.execute("ALTER TABLE history_raw_new RENAME CONSTRAINT pk_history_raw TO pk_history_raw_new")
    op.create_table(
        "history_raw",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("device_id", sa.String(length=64), nullable=False),
        sa.Column("metric", sa.String(length=32), nullable=False),
        sa.Column("ts", sa.Float(), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_history_raw")),
    )
    op.create_index("ix_history_raw_series_ts", "history_raw", ["device_id", "metric", "ts"])
    op.execute(
        "INSERT INTO history_raw (device_id, metric, ts, value) "
        "SELECT device_id, metric, extract(epoch FROM ts), value FROM history_raw_new ORDER BY ts"
    )
    op.drop_table("history_raw_new")
