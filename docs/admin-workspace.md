# Urban Tandoor staff workspace

The dashboard is served at /admin on the same origin as the API. It uses the existing Tandoor container and database.

## Create the first owner

After the database migration, run the following on the Tandoor VPS. Enter the owner password at the hidden prompt. The password must contain at least 12 characters.

~~~bash
read -r -p 'Owner email: ' OWNER_EMAIL
read -r -s -p 'Owner password: ' OWNER_PASSWORD
printf '\n'
export OWNER_EMAIL OWNER_PASSWORD
docker exec -e OWNER_EMAIL -e OWNER_PASSWORD tandoor-api python -m scripts.create_owner
unset OWNER_EMAIL OWNER_PASSWORD
~~~

The first login requires a password change. Owners can then create staff accounts in the Staff page. Temporary passwords are shown once. Share them through a secure channel.

## Access

Owners manage staff and business settings. Managers manage orders, reports, tickets and menu availability within their assigned scope. A branch-scoped manager can edit availability at that branch. Shared dish definitions and pairings require an all-branch account. Kitchen accounts require a branch and can start preparation or mark orders ready.

Cookies are Secure, HttpOnly and SameSite Strict. Staff sessions use a 15-minute access token and a rotating refresh token with a seven-day absolute lifetime. The database stores token hashes. Staff writes require X-Requested-With. Five failed logins lock the account for 15 minutes. The existing admin key remains available to scripts.

## Demo orders

~~~bash
docker exec tandoor-api python -m scripts.seed_demo_orders
docker exec tandoor-api python -m scripts.seed_demo_orders --clear
~~~

The seed creates 300 marked demo orders across active branches and is safe to rerun. Demo orders appear in reports and are labelled in the order board. They carry a DO NOT FULFILL instruction. Clearing removes only marked demo orders and unreferenced demo customers. The command stops if demo orders have staff notes or support tickets.

## Screens

Overview shows daily metrics, revenue and order-type charts, recent orders, tickets and top dishes. Orders provides a live board, a filterable table and a detail drawer with status history, notes and thermal print views. Menu shows branch switches and a photo editor. Reports includes date and branch filtering and CSV export. Staff and Settings are available to owners.

## Local checks

~~~bash
uv run ruff check .
uv run pytest -q
cd admin
npm ci
npm test
npm run build
~~~
