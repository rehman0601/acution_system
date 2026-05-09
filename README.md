# 🏷️ Real-Time Auction System

A high-concurrency, real-time bidding platform built with **FastAPI**, **Redis**, and **WebSockets**. Designed to handle simultaneous bids without race conditions using atomic Redis Lua scripting, with live bid updates pushed to all connected clients instantly.

---

## ✨ Features

- ⚡ **Race-condition-free bidding** — atomic Redis Lua scripts ensure only one winner per bid slot, even under heavy concurrency
- 📡 **Real-time updates** — WebSocket push notifications broadcast new highest bids to all subscribers instantly
- 🔀 **Dual-path architecture** — sub-millisecond bid responses via Redis fast-path; durable DB writes via async background tasks
- 🗄️ **Persistent storage** — all users, auctions, and accepted bids are durably stored via SQLAlchemy ORM
- 🔌 **Swap-ready** — built with SQLite for local dev; swap to PostgreSQL and real Redis for production with zero code changes

---

## 🏗️ Architecture Overview

```
Client (REST + WebSocket)
        │
        ▼
  FastAPI (Uvicorn)
   ├── REST Routes ────────────────────────────────┐
   │    POST /auctions                             │
   │    POST /auctions/{id}/bids  ──► Redis Lua   │
   │    GET  /auctions/{id}       ◄── Redis read  │
   │                                               │
   └── WebSocket /ws/auctions/{id}/stream          │
        ▲                                          │
        │ Broadcast                                │
        └── BackgroundTask ◄──────────────────────┘
             ├── Write bid → SQLite / PostgreSQL
             └── Push event → all WS subscribers
```

For a full architecture walkthrough, see [System_Design_Auction_System.md](./System_Design_Auction_System.md).

---

## 🚀 Getting Started

### Prerequisites

- Python 3.10+
- `pip`

### 1. Clone the repository

```bash
git clone <your-repo-url>
cd acution_system
```

### 2. Create and activate a virtual environment

```bash
python3 -m venv venv
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Run the server

```bash
uvicorn main:app --reload
```

The API will be available at **http://localhost:8000**.
Interactive docs at **http://localhost:8000/docs**.

---

## 📖 API Reference

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/users` | Create a new user |
| `POST` | `/auctions` | Create a new auction |
| `GET` | `/auctions/{auction_id}` | Get auction details + live highest bid |
| `POST` | `/auctions/{auction_id}/bids` | Place a bid (atomic, race-condition-free) |
| `WS` | `/ws/auctions/{auction_id}/stream` | Subscribe to real-time bid updates |

### Example: Create a User

```bash
curl -X POST http://localhost:8000/users \
  -H "Content-Type: application/json" \
  -d '{"name": "Alice", "email": "alice@example.com"}'
```

### Example: Create an Auction

```bash
curl -X POST http://localhost:8000/auctions \
  -H "Content-Type: application/json" \
  -d '{"title": "Vintage Watch", "base_price": 100.0, "duration_minutes": 30}'
```

### Example: Place a Bid

```bash
curl -X POST http://localhost:8000/auctions/{auction_id}/bids \
  -H "Content-Type: application/json" \
  -d '{"user_id": "{user_id}", "bid_amount": 150.0}'
```

### Example: Connect to WebSocket (Python)

```python
import asyncio, websockets

async def listen(auction_id: str):
    uri = f"ws://localhost:8000/ws/auctions/{auction_id}/stream"
    async with websockets.connect(uri) as ws:
        while True:
            print(await ws.recv())

asyncio.run(listen("your-auction-id"))
```

A ready-to-run script is included at [`test_websocket_client.py`](./test_websocket_client.py).

---

## 🧠 How Concurrency is Handled

All bid validation runs through an **atomic Redis Lua script** executed via `EVAL`. Because Redis processes commands sequentially in a single thread, the Lua script is guaranteed to run without interruption:

```lua
-- Simplified logic
if auction.status != "ACTIVE" → return -1  (auction closed)
if bid_amount <= highest_bid  → return 0   (too low)
else update highest_bid       → return 1   (accepted ✅)
```

This means even if 1,000 users bid at the exact same millisecond, Redis processes them one by one — no two bids can simultaneously claim the highest bid slot.

---

## 📁 Project Structure

```
acution_system/
├── main.py                      # FastAPI app: all routes + WebSocket + ConnectionManager
├── models.py                    # SQLAlchemy ORM: User, Auction, Bid
├── database.py                  # DB engine, session factory, Base
├── redis_client.py              # Redis connection, Lua script, helper functions
├── requirements.txt             # Python dependencies
├── test_websocket_client.py     # Dev script for testing WebSocket connection
├── System_Design_Auction_System.md  # Full system design document
└── auction.db                   # SQLite DB (auto-created on first run)
```

---

## 🔧 Dependencies

| Package | Purpose |
|---|---|
| `fastapi` | Web framework + WebSocket support |
| `uvicorn` | ASGI server |
| `sqlalchemy` | ORM for database models |
| `pydantic` | Request/response validation |
| `fakeredis` | In-memory Redis simulator (dev only) |
| `websockets` | WebSocket client (for testing) |

---

## 🛣️ Production Roadmap

The current implementation uses `fakeredis` and SQLite for simplicity. For a production deployment:

- [ ] Replace `fakeredis` → real **Redis** (with AOF persistence)
- [ ] Replace SQLite → **PostgreSQL**
- [ ] Add **Alembic** for DB migrations
- [ ] Add **Redis Pub/Sub** to support horizontal WebSocket scaling
- [ ] Introduce **Kafka** between bid acceptance and DB writes for durability
- [ ] Add **JWT authentication** and user authorization
- [ ] Add a **scheduler** (APScheduler / Celery) to auto-close auctions at `end_time`
- [ ] Add `GET /auctions/{id}/bids` bid history endpoint
- [ ] Add **Prometheus + Grafana** for metrics and observability

---

## 📄 License

MIT
