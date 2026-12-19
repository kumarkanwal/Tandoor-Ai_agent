# Tandoor VPS state

## Application

The Tandoor API, widget and staff workspace share the existing tandoor-api container on the Tandoor VPS. The staff workspace is served under /admin. The dashboard build is included in the API image. No new DNS record, proxy configuration or container is required.

## Database

The existing private tandoor-postgres container stores staff accounts, hashed sessions, audit logs, business settings and order notes. The admin migration also adds demo markers to orders and customers and ticket assignment. Existing database backups cover these tables.

The production demo seed created 300 marked orders and 30 fictional customers across both branches. Demo orders carry a DO NOT FULFILL instruction and are included in reports. The live acceptance check moved DEMO-000273 and DEMO-000244 to Accepted. Raita was restored to Rs 80 and available at both branches after testing. Temporary QA staff accounts were deactivated and their sessions revoked.

## Operations

See docs/admin-workspace.md for owner creation, staff access and demo data commands. The Tandoor CI workflow requires backend, widget, admin and Docker checks before deploying main.

## Changelog

- 2026-12-19 — Added the staff workspace, staff sessions, audit log and business settings. Seeded 300 marked demo orders and verified owner and kitchen access on the live site.
