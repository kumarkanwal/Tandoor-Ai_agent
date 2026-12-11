# Urban Tandoor & Grill – Restaurant Assistant BOT

An AI restaurant assistant for **Urban Tandoor & Grill**, a fictional multi-cuisine restaurant in Karachi, Pakistan. It is a FastAPI backend on Neon PostgreSQL with an LLM chat agent that answers guest questions using **tool calling** and **pgvector semantic search**.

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

When `GROQ_API_KEY` is set, chat and intent classification use the selected Groq
model. Otherwise, if `OPENROUTER_API_KEY` is set, they use OpenRouter; if neither
key is set, chat falls back to Cohere. Embeddings and semantic
search still use the Cohere key and embedding model. Restart the server after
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

**Endpoint:** `POST /api/v1/chat`

### How it works

1. The guest sends a message.
2. Input validation rejects blank, oversized, and invalid control-character messages.
3. The LLM classifies one or more intents (order taking, complaint, order status,
   restaurant information). The classification is a hint, and can be uncertain.
4. The assistant uses its instructions and tools to answer or prepare an order.
5. A reviewed order is saved only after the customer replies `CONFIRM ORDER` in
   the same conversation. Prices and availability are checked again before saving.

Order drafts and conversation history are held in process memory and reset on
restart; use a single server process. Orders and complaints are stored in the
database. The staff endpoints under `/api/v1/staff` require the `X-Staff-Key`
header matching `STAFF_API_KEY`. Staff can view orders with their items, update
order statuses, and view complaints. Complaints are not automatically notified
to staff; staff must check the queue. No payment, delivery dispatch, stock
reservation, or external POS integration is provided. Use HTTPS and protect the
staff key when deploying.

Recommendations use available items at the chosen branch. Rice dishes match
other rice dishes by name; other alternatives share the source item's category.
Pairing candidates come from side/drink categories or side dish names.
Categories may be broad or missing, so the assistant should check customer
preferences and should not promise dietary or allergen suitability. Semantic
search depends on indexed documents, which can be stale until re-indexed.
Prompt instructions and input validation are limited guardrails, not a dedicated
moderation service or a guarantee against prompt injection.

### Tools

| Tool | Purpose |
|---|---|
| `search_restaurant_info` | Semantic search over menu + restaurant profile |
| `find_menu_items` | Menu lookup by name, category or max price |
| `check_availability` | Dish availability per branch |
| `get_recipe` | Ingredients and quantity per portion |
| `list_branches` | Branch address, hours and seating |
| `prepare_order` | Validate an order and prepare it for customer confirmation |
| `get_order_status` | Retrieve the current stored status by order reference |
| `record_complaint` | Record a complaint in the staff queue |
| `recommend_items` | Find available alternative or side/drink candidates |

### Example

**Request**

```json
{
  "message": "Biryani kitne ki hai aur PECHS mein available hai?",
  "history": []
}
```

**Response**

```json
{
  "reply": "Chicken Biryani PKR 420 aur Beef Biryani PKR 520 ki hai. Dono PECHS mein available hain.",
  "tools_used": [
    {"tool": "find_menu_items", "arguments": "{\"name\":\"Biryani\"}"},
    {"tool": "check_availability", "arguments": "{\"item_name\":\"Biryani\",\"branch\":\"PECHS\"}"}
  ]
}
```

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
