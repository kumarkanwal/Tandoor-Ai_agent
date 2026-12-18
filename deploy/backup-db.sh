#!/bin/bash
set -euo pipefail
umask 077
dir=/root/backups/tandoor
install -d -m 700 "$dir"
cd "$dir"
exec 9>/run/lock/tandoor-db-backup.lock
flock -n 9
archive="db-$(date -u +%F).dump"
temp=$(mktemp .db-XXXXXXXX)
trap 'rm -f -- "$temp"' EXIT
docker exec tandoor-postgres pg_dump -U postgres -d tandoor -Fc --no-owner --no-privileges > "$temp"
docker exec -i tandoor-postgres pg_restore --list < "$temp" >/dev/null
chmod 600 "$temp"
mv -f -- "$temp" "$archive"
cutoff=$(date -u -d '6 days ago' +%F)
for file in db-????-??-??.dump; do
  if [[ "$file" =~ ^db-[0-9]{4}-[0-9]{2}-[0-9]{2}\.dump$ && "$file" < "db-$cutoff.dump" ]]; then
    rm -- "$file"
  fi
done
