# Urban Tandoor operations

Work in `/root/apps/tandoor`. The ignored .env must be owned by root with permissions 600. Use only application settings, never SSH key material. Keep the production admin and order signing secrets stable across releases.

## Release

Push to main after review. Actions tests Python 3.12 with isolated pgvector, tests the Node 22 widget and builds the image. Only a successful current main revision deploys. The host key is pinned. The runner reads VPS_HOST, VPS_USER and VPS_SSH_KEY from repository Actions secrets. Never log these values. Keep all server-only files untracked.

The release script tags the running image, runs Compose with migrations first and checks public health for 60 seconds. A failed probe restores the previous API image and fails the job. Migrations are not reversed. Use backward-compatible migrations. To exercise rollback under the deployment lock, run `flock /run/lock/tandoor-deploy.lock env TANDOOR_PROBE=missing-health-check bash deploy/release.sh`. This overrides only that invocation. Verify the image and public health afterwards.

## Photos

Name files after menu items. From the workstation run

```sh
scp ./photos/* root@tandoor.kanwalkumar.com:/root/apps/tandoor/data/menu_images/
```

On the VPS ensure UID 10001 can read the uploaded files, then run

```sh
cd /root/apps/tandoor
docker compose --env-file .env -f deploy/docker-compose.prod.yml run --rm --no-deps tandoor-api python -m scripts.attach_menu_images
```

The incoming directory is mounted read-only. Processed files live in the tandoor-menu-images volume. Allow one minute for cache refresh. Install deploy/tandoor-backup as /etc/cron.d/tandoor-backup with mode 644. Each Sunday at 04:35 server time it creates and checks a compressed archive in /root/backups/tandoor and retains four. This covers photos only. For a manual archive run `bash deploy/backup.sh`.

## Checks

Check /health, /health/db, /docs, / and /website after a deployment. Use `docker compose --env-file .env -f deploy/docker-compose.prod.yml ps -a` to check migrations and API health. Never restart the shared proxy or Docker, publish host ports, or run a system-wide prune.

## Private production database

Run commands as root from /root/apps/tandoor. Keep .env mode 600 and never log it or render expanded Compose config. Set POSTGRES_PASSWORD and TANDOOR_PASSWORD to independent random passwords. Generate hexadecimal values so the application password needs no URL escaping. The server DATABASE_URL uses the tandoor role with TANDOOR_PASSWORD, host tandoor-postgres, port 5432, database tandoor and query sslmode=disable. Only this private host and explicit local CI connections may opt out of TLS. Development continues to use Neon over TLS.

PostgreSQL 16 with pgvector uses only the internal network tandoor-internal and the volume tandoor-postgres-data. No port is published. The initial entrypoint creates the application role and vector extension on an empty volume. Changing .env alone does not rotate existing database credentials. The migration service waits for Postgres and the API waits for migrations. Never run Compose down with volume removal.

Connect from the server through the local container socket

```sh
docker exec -it tandoor-postgres psql -U tandoor -d tandoor
docker exec tandoor-api alembic current
docker exec tandoor-api alembic heads
```

## Database backups and restore

Install both schedules with `install -m 644 deploy/tandoor-backup /etc/cron.d/tandoor-backup`. The database job runs daily at 03:30 UTC, checks the archive catalog and atomically publishes /root/backups/tandoor/db-YYYY-MM-DD.dump (600). It retains the current UTC date and six previous dates. These backups are on the same VPS. Keep a separate encrypted off-site copy for disaster recovery. Never mix the weekly photo tarballs with the database restore.

```sh
bash deploy/backup-db.sh
dump=/root/backups/tandoor/db-$(date -u +%F).dump
docker exec -i tandoor-postgres pg_restore -l < "$dump" | grep -c 'TABLE DATA'
```

Rehearse first with a fresh isolated container. Use an unused name. Temporary trust authentication is confined to a disposable container without network access. Run the commands in order and stop on errors.

```sh
docker run -d --name tandoor-restore-test --network none --tmpfs /var/lib/postgresql/data:rw,size=512m -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=tandoor pgvector/pgvector:pg16
until docker exec tandoor-restore-test pg_isready -h 127.0.0.1 -U postgres -d tandoor; do sleep 1; done
docker exec tandoor-restore-test psql -U postgres -d tandoor -v ON_ERROR_STOP=1 -c 'CREATE ROLE tandoor LOGIN; ALTER DATABASE tandoor OWNER TO tandoor; CREATE EXTENSION vector;'
docker exec -i tandoor-restore-test pg_restore --single-transaction --exit-on-error --no-owner --no-privileges --no-comments -U tandoor -d tandoor < "$dump"
docker exec tandoor-restore-test psql -U tandoor -d tandoor -c 'TABLE alembic_version' -c 'SELECT count(*), count(image_url) FROM menu_item' -c 'SELECT count(embedding) FROM restaurant_document'
docker rm -f tandoor-restore-test
```

For production recovery, lock out releases with /run/lock/tandoor-deploy.lock, stop only tandoor-api, and take a separate safety dump without overwriting the selected backup. Restore into a new, empty database owned by tandoor on the production container. Create vector as postgres before pg_restore. Keep the previous database intact.

```sh
docker exec tandoor-postgres createdb -U postgres -O tandoor tandoor_recovered
docker exec tandoor-postgres psql -U postgres -d tandoor_recovered -v ON_ERROR_STOP=1 -c 'CREATE EXTENSION vector'
docker exec -i tandoor-postgres pg_restore --single-transaction --exit-on-error --no-owner --no-privileges --no-comments -U tandoor -d tandoor_recovered < "$dump"
```

Compare table counts, sequences, menu URLs, embeddings and schema head. With application connections closed, rename the previous database to an unused safety name and tandoor_recovered to tandoor using psql connected to postgres. Run Compose up -d, check /health/db and verify the public menu. On failure stop writes and reconcile any new records before switching back. Neon is development only after cutover. The initial Neon custom archive requires PostgreSQL 18 tools, unlike the daily PostgreSQL 16 backups.
