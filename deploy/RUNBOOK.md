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
docker compose -f deploy/docker-compose.prod.yml run --rm --no-deps tandoor-api python -m scripts.attach_menu_images
```

The incoming directory is mounted read-only. Processed files live in the tandoor-menu-images volume. Allow one minute for cache refresh. Install deploy/tandoor-backup as /etc/cron.d/tandoor-backup with mode 644. Each Sunday at 04:35 server time it creates and checks a compressed archive in /root/backups/tandoor and retains four. This covers photos only. For a manual archive run `bash deploy/backup.sh`.

## Checks

Check /health, /health/db, /docs, / and /website after a deployment. Use `docker compose -f deploy/docker-compose.prod.yml ps -a` to check migrations and API health. Never restart the shared proxy or Docker, publish host ports, or run a system-wide prune.
