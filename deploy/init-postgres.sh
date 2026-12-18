#!/bin/bash
set -euo pipefail
psql -v ON_ERROR_STOP=1 --username postgres --dbname tandoor <<'SQL'
\getenv app_password TANDOOR_PASSWORD
CREATE ROLE tandoor LOGIN PASSWORD :'app_password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
ALTER DATABASE tandoor OWNER TO tandoor;
CREATE EXTENSION IF NOT EXISTS vector;
SQL
