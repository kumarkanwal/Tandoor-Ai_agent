#!/bin/bash
set -euo pipefail
cd /root/apps/tandoor
compose=(docker compose --env-file .env -f deploy/docker-compose.prod.yml)
old=$(docker inspect --format '{{.Image}}' tandoor-api 2>/dev/null || true)
if [[ -n "$old" ]]; then docker tag "$old" tandoor-api:previous; fi
rollback() {
  if [[ -n "$old" ]]; then
    docker tag tandoor-api:previous tandoor-api:latest
    "${compose[@]}" up -d --no-deps --no-build --force-recreate tandoor-api
    test "$(docker inspect --format '{{.Image}}' tandoor-api)" = "$old"
    echo 'Restored previous API image'
  fi
  exit 1
}
"${compose[@]}" up -d --build || rollback
deadline=$((SECONDS+60))
while (( SECONDS < deadline )); do
  if curl -fsS --max-time 4 "https://tandoor.kanwalkumar.com/${TANDOOR_PROBE:-health/db}" | grep -q '"status":"healthy"'; then
    docker image prune -f --filter label=com.kanwalkumar.project=tandoor
    exit 0
  fi
  sleep 2
done
rollback
