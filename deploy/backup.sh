#!/bin/bash
set -euo pipefail
umask 077
dir=/root/backups/tandoor
install -d -m 700 "$dir"
cd "$dir"
archive="menu-$(date -u +%Y%m%dT%H%M%SZ).tar.gz"
volume=$(docker volume inspect --format '{{.Mountpoint}}' tandoor-menu-images)
tar -czf "$archive.tmp" -C "$volume" .
tar -tzf "$archive.tmp" >/dev/null
mv "$archive.tmp" "$archive"
ls -1t menu-*.tar.gz | tail -n +5 | xargs -r rm --
