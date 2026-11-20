"""PostgreSQL + PostGIS connection helpers.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg.rows import dict_row

from world_engine.config import SCHEMA_PATH, get_database_url


@contextmanager
def get_connection(dsn: str | None = None) -> Iterator[psycopg.Connection]:
    """Open a PostGIS connection with dict_row factory and automatic cleanup."""
    conn = psycopg.connect(dsn or get_database_url(), row_factory=dict_row)
    try:
        yield conn
    finally:
        conn.close()


def apply_schema(dsn: str | None = None) -> None:
    """Apply docs/toronto-3d-intelligence/SCHEMA.sql idempotently."""
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()
