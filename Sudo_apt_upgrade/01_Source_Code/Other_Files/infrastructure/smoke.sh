#!/usr/bin/env bash
set -euo pipefail
curl -fsS http://localhost:5173/ >/dev/null
curl -fsS http://localhost:8000/health/live
curl -fsS http://localhost:8000/health/ready
cd "$(dirname "$0")/../backend"
uv run python -c 'from app.core.database import db
with db() as s:
 print(s.one("select postgis_version(),cast(\x27[1,0]\x27 as vector) <=> cast(\x27[1,0]\x27 as vector) as distance"))'
