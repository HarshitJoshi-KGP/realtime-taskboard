#!/bin/sh
# Production start: update the database, then serve. One process, because one free instance has one CPU share.
set -e
alembic upgrade head
# --forwarded-allow-ips: the app is only reachable through the host's proxy, which reports the visitor's address.
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}" --proxy-headers --forwarded-allow-ips="*"
