#!/usr/bin/env sh
# Proprietary Commercial Script — Toronto Urban & Subsurface Intelligence
# Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
#
# Manages an isolated, project-local PostgreSQL 14 + PostGIS 3.5 cluster in data/pgdata
# on loopback port 5433 (so it never conflicts with system PostgreSQL instances on 5432).

set -eu

ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PG_BIN="/opt/homebrew/opt/postgresql@14/bin"
PGDATA="${WORLD_PGDATA:-$ROOT_DIR/data/pgdata}"
PGPORT="${WORLD_PGPORT:-5433}"
PGDB="${WORLD_PGDB:-toronto_world}"
PGLOG="${WORLD_PGLOG:-$ROOT_DIR/data/pgdata.log}"
SOCKET_DIR="/tmp"

if [ ! -x "$PG_BIN/postgres" ]; then
    echo "Error: PostgreSQL 14 with PostGIS expected at $PG_BIN" >&2
    exit 1
fi

cmd="${1:-status}"

case "$cmd" in
    init)
        if [ ! -f "$PGDATA/PG_VERSION" ]; then
            mkdir -p "$PGDATA"
            "$PG_BIN/initdb" -D "$PGDATA" -E UTF8 --locale=C -A trust
            printf "\nlisten_addresses = '127.0.0.1'\nport = %s\nunix_socket_directories = '%s'\n" "$PGPORT" "$SOCKET_DIR" >> "$PGDATA/postgresql.conf"
        else
            echo "Cluster already initialized at $PGDATA"
        fi
        ;;
    start)
        if [ ! -f "$PGDATA/PG_VERSION" ]; then
            "$0" init
        fi
        if "$PG_BIN/pg_ctl" -D "$PGDATA" status >/dev/null 2>&1; then
            echo "PostgreSQL 14 (PostGIS) already running on 127.0.0.1:$PGPORT"
        else
            "$PG_BIN/pg_ctl" -D "$PGDATA" -l "$PGLOG" -o "-p $PGPORT -k $SOCKET_DIR" start
        fi
        if ! "$PG_BIN/psql" -h 127.0.0.1 -p "$PGPORT" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$PGDB'" | grep -q 1; then
            "$PG_BIN/createdb" -h 127.0.0.1 -p "$PGPORT" "$PGDB"
        fi
        PGOPTIONS='-c client_min_messages=warning' "$PG_BIN/psql" -X -P pager=off -q -h 127.0.0.1 -p "$PGPORT" -d "$PGDB" -v ON_ERROR_STOP=1 -f "$ROOT_DIR/docs/toronto-3d-intelligence/SCHEMA.sql"
        "$PG_BIN/psql" -X -P pager=off -tA -h 127.0.0.1 -p "$PGPORT" -d "$PGDB" -c "SELECT 'PostGIS ready: ' || PostGIS_Version();"
        ;;
    stop)
        if "$PG_BIN/pg_ctl" -D "$PGDATA" status >/dev/null 2>&1; then
            "$PG_BIN/pg_ctl" -D "$PGDATA" stop -m fast
        else
            echo "PostgreSQL 14 cluster is not running."
        fi
        ;;
    status)
        "$PG_BIN/pg_ctl" -D "$PGDATA" status || true
        "$PG_BIN/pg_isready" -h 127.0.0.1 -p "$PGPORT" -d "$PGDB" || true
        ;;
    *)
        echo "Usage: $0 {init|start|stop|status}" >&2
        exit 2
        ;;
esac
