# Urban Tandoor & Grill – Restaurant Assistant BOT

An AI restaurant assistant for **Urban Tandoor & Grill**, a fictional multi-cuisine restaurant in Karachi, Pakistan. It is a FastAPI backend on Neon PostgreSQL with an LLM chat agent that answers guest questions using **tool calling** and **pgvector semantic search**.

## Ordering assistant setup

Configure `.env` using `.env.example`. `GST_RATE` is required; `0.15` is an example,
not a tax determination. Set independent, long random values for `ADMIN_API_KEY`
and `ORDER_TOKEN_SECRET`. `DELIVERY_MIN_ORDER_PKR`, `DELIVERY_FEE_PKR` and
`FREE_DELIVERY_THRESHOLD_PKR` default to 500, 100 and 1000. `ALLOWED_ORIGINS` is
a comma-separated origin list; an empty value permits no cross-origin browser
requests. `MESSAGE_RATE_LIMIT` defaults to 20 per minute per session and IP;
the limiter is process-local. `SESSION_IDLE_HOURS` defaults to 24.

From a new database with pgvector available:

```powershell
uv sync
uv run alembic upgrade head
uv run python -m scripts.import_data
uv run python -m scripts.sync_menu_catalog
uv run python -m scripts.seed_menu_attributes
uv run python -m scripts.index_documents
uv run uvicorn app.main:app --reload
```

Import and catalog sync are only needed when loading the supplied workbooks.
The seed uses name/category heuristics for serving sizes, preparation times,
spice and vegetarian classification. Review these with staff before use; running
the seed again reapplies the defaults. Indexing sends changed menu, branch and
restaurant-profile text to Cohere and stores vectors in PostgreSQL.

The inventory workbook does not provide reliable branch-level availability.
Imported availability is therefore unknown, not available. In `/docs`, use
`GET /api/v1/menu-availability` to find a record, then set `is_available` with
`PATCH /api/v1/menu-availability/{id}` and the `X-Admin-Key` header before trying
an order. Do this only when the branch has confirmed availability.

For demo data, you can instead set every active item available at both branches,
or select a branch and item to change their status:

```powershell
uv run python -m scripts.set_availability --all
uv run python -m scripts.set_availability --branch PECHS --item MENU001 --unavailable
uv run python -m scripts.index_documents
```

`--branch` and `--item` accept codes or unambiguous names. Either filter can be
omitted to target both branches or all active items respectively. Omit
`--unavailable` to mark the selected items available. Re-index after changes so
search documents reflect the updated availability.

### Trying a dine-in order in `/docs`

1. Call `POST /api/v1/chat/sessions` and copy `session_id`.
2. Send a message to `POST /api/v1/chat/sessions/{session_id}/messages`, for
   example: “I want one available chicken dish, dine-in at PECHS, for two.”
   Answer any follow-up questions, including name, phone and special requests.
3. Ask to review. The reply presents the cart, GST, delivery fee and total. Send
   a separate `yes` message only after checking the bill. The reply returns the
   order number; no payment is collected.
4. Call `GET /api/v1/admin/orders` with `X-Admin-Key`, find its numeric ID, and
   call `PATCH /api/v1/admin/orders/{id}/status` with `{"status":"accepted"}`.
   Status changes follow the server's transition rules and are recorded in history.
5. For delivery, create another session and choose a food subtotal below PKR 500;
   the review reports the shortfall and does not place an order.

`GET /api/v1/orders/track` needs both the order number and phone. Session message
history and cart are restored with the session GET endpoints. Idle sessions are
expired and carts cleared on access and by an hourly process; run
`uv run python -m scripts.expire_sessions` for a one-off cleanup. The old
`POST /api/v1/chat` is deprecated and cannot confirm orders. Public menu and
branch reads remain available; supplier, ingredient and recipe reads require the
admin key because they contain internal information. All existing CRUD writes
require the admin key.

### Menu photos and chat widget

Put JPEG, PNG or WebP files in `data/menu_images/` named after a menu code or
dish-name slug, then run `uv run python -m scripts.attach_menu_images`. Files are
validated and converted to WebP; generated files in `static/menu/` are ignored by
Git. A staff user can instead upload through
`POST /api/v1/admin/menu-items/{id}/image` with `X-Admin-Key` and a multipart
`file` field, or remove an image using the corresponding DELETE endpoint. Image
uploads are limited to 5 MB and resized to at most 800 pixels wide.

For the embeddable guest widget, run `npm install` and `npm run dev` in `widget/`.
The script builds the bundle first; with the backend running, the demo loads it
from `/widget/urban-tandoor-widget.js`. See [widget/README.md](widget/README.md)
for the embed tag, API contract and development commands. The localhost Vite
origins must be included in `ALLOWED_ORIGINS`.

---

## Features

- 🤖 **AI chat assistant**: answers in English or Roman Urdu
- 🔎 **Semantic search**: pgvector search over the menu and restaurant profile
- 🛠️ **Tool calling**: the LLM queries live database data (prices, availability, recipes)
- 🍽️ **REST API**: CRUD for branches, suppliers, ingredients, menu items, recipes and availability
- 📥 **Data pipeline**: validated Excel import into the database

---

## Restaurant Profile

Two independently operated branches, both open **24/7**:

| Branch Code | Branch |
|---|---|
| `UTG-KHI-001` | PECHS |
| `UTG-KHI-002` | Gulshan-e-Iqbal |

Each branch has its own inventory, kitchen and operations.

---

## Technology Stack

| Area | Tools |
|---|---|
| Language | Python 3.12+, uv |
| API | FastAPI, Uvicorn |
| Database | Neon PostgreSQL, pgvector, SQLModel, SQLAlchemy (async), asyncpg, Alembic |
| AI | Cohere `command-a-03-2025` (chat + tool calling), Cohere `embed-v4.0` (embeddings) |
| Data | Pandas, OpenPyXL |
| Testing | pytest, pytest-asyncio, HTTPX, Ruff |

---

## Project Structure

```
app/
├── ai/                     # AI chat assistant
│   ├── agent.py            # tool-calling loop (LLM → tool → LLM)
│   ├── prompts.py          # system prompt
│   ├── cohere_client.py    # shared Cohere client
│   ├── embeddings.py       # text → vectors
│   ├── retriever.py        # pgvector similarity search
│   ├── document_builder.py # builds menu/branch/profile documents
│   ├── indexer.py          # embeds + saves documents
│   ├── profile_reader.py   # reads the restaurant profile .docx
│   └── tools/              # functions the LLM can call
├── api/                    # routes (v1 + health)
├── models/                 # database tables
├── schemas/                # request/response models
├── services/               # business logic
├── repositories/           # database queries
└── pipeline/               # Excel import
scripts/                    # setup & data commands
alembic/                    # database migrations
data/                       # source Excel + profile files
tests/                      # pytest suite
```

---

## Installation

```powershell
uv venv
uv sync
```

Copy `.env.example` to `.env` and fill in your values:

```env
DATABASE_URL=postgresql://USER:PASSWORD@HOST/DATABASE?sslmode=require
EMBEDDING_API_KEY=your-cohere-key
EMBEDDING_MODEL=embed-v4.0
LLM_MODEL=command-a-03-2025
OPENROUTER_API_KEY=your-openrouter-key
OPENROUTER_MODEL=liquid/lfm-3-1.7b:free
GROQ_API_KEY=your-groq-key
GROQ_MODEL=llama-3.3-70b-versatile
STAFF_API_KEY=choose-a-long-random-secret
```

> ⚠️ Never commit `.env` or share its contents.

For the deprecated chat endpoint, when `GROQ_API_KEY` is set, chat and intent classification use the selected Groq
model. Otherwise, if `OPENROUTER_API_KEY` is set, they use OpenRouter; if neither
key is set, chat falls back to Cohere. Embeddings and semantic
search still use the Cohere key and embedding model. Session chat uses Cohere.
Restart the server after
changing `.env`. Free-model availability and rate limits are set by OpenRouter.

---

## First-Time Data Setup

```powershell
uv run alembic upgrade head                 # create tables + vector column
uv run python -m scripts.import_data        # load inventory workbook
uv run python -m scripts.sync_menu_catalog  # add prices + descriptions
uv run python -m scripts.index_documents    # embed documents with Cohere
```

Re-run `index_documents` after menu data changes. Unchanged documents are skipped.

---

## Run the Server

```powershell
uv run uvicorn app.main:app --reload
```

| URL | Purpose |
|---|---|
| http://127.0.0.1:8000/docs | Swagger UI |
| http://127.0.0.1:8000/health | App health |
| http://127.0.0.1:8000/health/db | Database health |

---

## AI Chat Assistant

**Session endpoint:** `POST /api/v1/chat/sessions`

### How it works

The server stores session state, messages and carts in PostgreSQL. Each message
loads recent history, and server-side services compute the bill. A fresh review
and a separate explicit confirmation are required before an order is saved.
Availability and prices are checked again during placement. Support tickets are
recorded for staff review; they do not notify staff automatically. No payment,
delivery dispatch, stock reservation or external POS integration is provided.
Semantic search depends on indexed documents, so re-index after menu changes.

---

## REST API

All endpoints are under `/api/v1`. List endpoints support `limit` and `offset` pagination.

| Resource | Endpoint | Notes |
|---|---|---|
| Branches | `/branches` | Delete = deactivate (`is_active=false`) |
| Suppliers | `/suppliers` | Filters: `is_active`, `supply_category` |
| Ingredients | `/ingredients` | Filters: `is_active`, `category`, `supplier_id` |
| Menu items | `/menu-items` | Filters: `is_active`, `category` |
| Recipe items | `/recipe-items` | Unique menu item + ingredient pair |
| Menu availability | `/menu-availability` | One record per branch + menu item |
| Chat | `/chat` | AI assistant |

---

## Database Migrations

```powershell
uv run alembic revision --autogenerate -m "describe change"   # create migration
uv run alembic upgrade head                                   # apply migrations
uv run alembic upgrade head --sql                             # preview SQL only
```

Review generated migrations before applying them.

---

## Tests

```powershell
uv run pytest
```

---

## Roadmap

- [x] Project setup and health endpoint
- [x] Neon PostgreSQL + Alembic migrations
- [x] Data models and Excel import
- [x] Menu and inventory APIs
- [x] Embeddings, vector search and LLM chat with tool calling
- [x] Basic order and complaint records with a staff queue
- [ ] Payments, delivery dispatch, POS integration and reservations
- [ ] Chat web UI

---

> **Note:** All restaurant data is synthetic demo data.

## Production

[Chat demo](https://tandoor.kanwalkumar.com/) · [Website demo](https://tandoor.kanwalkumar.com/website) · [Runbook](deploy/RUNBOOK.md)

Keep one Uvicorn worker. The menu cache, FAQ cache and rate limiter are process-local. Move them to shared storage such as Redis before scaling out.
