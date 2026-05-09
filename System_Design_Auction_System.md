# Auction / Bidding System  Technical Design

> **Problem Statement 92 | Student: Khan Rehman**
> Full problem statement, requirements, and Q&A: [Problem_Statement.md](./Problem_Statement.md)

---

## Deliverable 1: Architecture Diagram

The system follows a layered architecture that separates the real-time fast-path (Redis) from the durable slow-path (PostgreSQL), connected by an async background task layer.

```mermaid
graph TD
    Client[" Client Layer\nBrowser / Mobile App / CLI"]
    GW[" API Gateway / Load Balancer\nRate Limiting  Auth  Fair Timestamping"]
    AS[" Auction Service\nPOST /auctions\nGET /auctions/{id}"]
    NS[" Notification Service\nWebSocket Manager\nConnection Registry"]
    BS[" Bidding Service\nPOST /auctions/{id}/bids"]
    REDIS[" Redis\nauction:{id}\n status\n highest_bid\n highest_bidder\n\nLua Script - atomic eval"]
    DB[" PostgreSQL / SQLite\nvia SQLAlchemy\n\nTables:\n users\n auctions\n bids"]
    SCHED[" Scheduler\nMonitors end_time\nTriggers closure"]

    Client -->|REST / HTTP| GW
    Client -->|WebSocket ws://| GW
    GW --> AS
    GW --> NS
    GW --> BS
    AS --> DB
    BS -->|Fast Path - sync| REDIS
    BS -->|Slow Path - async BackgroundTask| DB
    DB -->|Bid persisted| NS
    REDIS -->|Bid accepted event| NS
    NS -->|Push broadcast| Client
    SCHED -->|close_auction| REDIS
    SCHED --> DB
```

### Component Responsibilities

| Component | Responsibility |
|---|---|
| **API Gateway / Load Balancer** | Routes requests, rate limiting, authentication, server-side bid timestamping |
| **Auction Service** | Manages auction lifecycle: create, fetch, and close auctions |
| **Bidding Service** | Core bid processing engine  validates and accepts/rejects bids atomically |
| **Notification Service** | Maintains WebSocket connections; broadcasts real-time bid and closure events |
| **Redis** | Source of truth for active auction state; runs atomic Lua scripts for bid validation |
| **PostgreSQL / SQLite** | Durable persistent storage for all users, auctions, and accepted bids |
| **Scheduler** | Monitors `end_time` of active auctions and triggers the closure sequence |

---

## Deliverable 2: Bidding Flow Design

Bid processing is split into a **synchronous fast-path** (Redis) and an **asynchronous slow-path** (DB + WebSocket). This ensures sub-millisecond response times without sacrificing consistency.

```mermaid
flowchart TD
    A([" Client\nPOST /auctions/{id}/bids"]) --> B

    B[" Bidding Service\nplace_bid_atomic()"]
    B --> C

    C{" Redis EVAL\nAtomic Lua Script\n1. Check auction status\n2. Compare bid vs highest_bid\n3. If higher  update Redis"}

    C -->|"return -1\nAuction closed / not found"| D
    C -->|"return 0\nBid too low"| E
    C -->|"return 1\nBid accepted"| F

    D[" 400 Bad Request\nAuction is closed or\ndoes not exist"]
    E[" 400 Bad Request\nBid must be strictly\nhigher than current highest"]
    F[" 200 OK\nBid accepted  response\nreturned to client immediately"]

    F --> G
    G[" BackgroundTask\nnon-blocking, runs after response"]

    G --> H
    G --> I

    H[" Write to Database\nINSERT new Bid row\nSQLite / PostgreSQL"]
    I[" Broadcast WebSocket\nPush NEW_HIGHEST_BID event\nto all auction subscribers"]
```

### Key Design Decisions

- **Fast-path response first:** The client gets `200 OK` immediately after Redis accepts the bid, before any DB write. Latency stays under 10ms.
- **Background task for slow-path:** Database writes and WebSocket broadcasts are non-blocking async tasks  they never delay the HTTP response.
- **Redis as authoritative live state:** During an auction, Redis holds the canonical `highest_bid`. PostgreSQL is the durable historical record, not the live source of truth.

---

## Deliverable 3: Data Model Design

### Entity-Relationship Diagram

```mermaid
erDiagram
    users {
        UUID id PK
        VARCHAR name
        VARCHAR email
    }

    auctions {
        UUID id PK
        VARCHAR title
        DECIMAL base_price
        TIMESTAMP start_time
        TIMESTAMP end_time
        ENUM status
        DECIMAL winning_bid_amount
        UUID winner_id FK
    }

    bids {
        UUID id PK
        UUID auction_id FK
        UUID user_id FK
        DECIMAL bid_amount
        TIMESTAMP bid_time
        ENUM status
    }

    users ||--o{ bids : "places"
    auctions ||--o{ bids : "receives"
    users ||--o| auctions : "wins"
```

### `users` Table

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | Primary Key | Auto-generated unique ID |
| `name` | VARCHAR | NOT NULL | User's display name |
| `email` | VARCHAR | UNIQUE, NOT NULL | User's email address |

### `auctions` Table

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | Primary Key | Auto-generated unique ID |
| `title` | VARCHAR | NOT NULL | Name of the auctioned item |
| `base_price` | DECIMAL | NOT NULL | Minimum starting bid amount |
| `start_time` | TIMESTAMP | NOT NULL | When the auction opens |
| `end_time` | TIMESTAMP | NOT NULL | When the auction closes |
| `status` | ENUM | NOT NULL | `PENDING`  `ACTIVE`  `CLOSED` |
| `winning_bid_amount` | DECIMAL | NULLABLE | Populated only after auction closes |
| `winner_id` | UUID | FK  `users.id`, NULLABLE | Populated only after auction closes |

### `bids` Table

| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | UUID | Primary Key | Auto-generated unique ID |
| `auction_id` | UUID | FK  `auctions.id` | Which auction this bid belongs to |
| `user_id` | UUID | FK  `users.id` | Who placed the bid |
| `bid_amount` | DECIMAL | NOT NULL | The bid value |
| `bid_time` | TIMESTAMP | NOT NULL | Server-side timestamp of bid acceptance |
| `status` | ENUM | NOT NULL | `ACCEPTED` (only accepted bids are persisted) |

### Redis State Schema

Active auction state is cached as a Redis Hash for O(1) lookup:

```
Key:    auction:{auction_id}

Fields:
  status            "ACTIVE" | "CLOSED"
  highest_bid       float  (e.g. "150.0")
  highest_bidder    user_id string
```

---

## Deliverable 4: API Design

### REST Endpoints

#### `POST /users`  Register a Bidder

**Request Body:**
```json
{ "name": "Alice", "email": "alice@example.com" }
```
**Response `200`:**
```json
{ "id": "uuid", "name": "Alice", "email": "alice@example.com" }
```

---

#### `POST /auctions`  Create an Auction

Automatically seeds auction state in Redis upon creation.

**Request Body:**
```json
{
  "title": "Vintage Rolex",
  "base_price": 500.00,
  "duration_minutes": 60
}
```
**Response `200`:**
```json
{
  "id": "uuid",
  "title": "Vintage Rolex",
  "base_price": 500.00,
  "status": "ACTIVE",
  "end_time": "2026-05-09T15:00:00Z"
}
```

---

#### `GET /auctions/{auction_id}`  Get Auction Details

`current_highest_bid` is served from Redis (not the DB) for real-time accuracy.

**Response `200`:**
```json
{
  "id": "uuid",
  "title": "Vintage Rolex",
  "base_price": 500.00,
  "status": "ACTIVE",
  "current_highest_bid": 750.00
}
```

---

#### `POST /auctions/{auction_id}/bids`  Place a Bid

Atomically validated via Redis Lua script.

**Request Body:**
```json
{ "user_id": "uuid", "bid_amount": 800.00 }
```

| Response | Code | Meaning |
|---|---|---|
| `{ "status": "SUCCESS", "message": "Bid accepted" }` | `200` | Bid is the new highest |
| `{ "detail": "Bid amount must be strictly higher than the current highest bid" }` | `400` | Bid too low |
| `{ "detail": "Auction is closed or does not exist" }` | `400` | Auction not active |

---

### WebSocket Endpoint

#### `WS /ws/auctions/{auction_id}/stream`  Subscribe to Live Updates

Connect using: `ws://localhost:8000/ws/auctions/{auction_id}/stream`

The server pushes events whenever a new highest bid is accepted or the auction closes.

**New Bid Event (Server  Client):**
```json
{
  "event": "NEW_HIGHEST_BID",
  "auction_id": "uuid",
  "bid_amount": 800.00,
  "user_id": "uuid",
  "timestamp": "2026-05-09T09:30:00.000000"
}
```

**Auction Closed Event (Server  Client):**
```json
{
  "event": "AUCTION_CLOSED",
  "auction_id": "uuid",
  "winner_id": "uuid",
  "winning_bid_amount": 800.00
}
```

---

## Deliverable 5: Consistency Strategy

### The Problem  Check-Then-Act Race Condition

A naive implementation reads `highest_bid`, compares, then writes. Under concurrency, two users can both read the same stale value, both pass validation, and both get accepted  producing two simultaneous "winners".

### The Solution  Atomic Redis Lua Script

Redis Lua scripts run via `EVAL` inside Redis's single-threaded engine. The entire read-compare-write cycle is one indivisible operation. No other command can execute between the read and the write.

```lua
-- Executed atomically; no other Redis command runs concurrently
local auction_key = 'auction:' .. KEYS[1]
local status      = redis.call('HGET', auction_key, 'status')
local highest_bid = redis.call('HGET', auction_key, 'highest_bid')

-- Guard: reject if auction is not active
if status ~= 'ACTIVE' then
    return -1
end

-- Guard: reject if bid is not strictly higher
if not highest_bid or tonumber(ARGV[2]) > tonumber(highest_bid) then
    redis.call('HSET', auction_key, 'highest_bid',    tonumber(ARGV[2]))
    redis.call('HSET', auction_key, 'highest_bidder', ARGV[1])
    return 1   -- ACCEPTED
else
    return 0   -- REJECTED (too low)
end
```

### Consistency Levels by Layer

| Layer | Consistency Model | Justification |
|---|---|---|
| **Redis (bid validation)** | Strong | Atomic Lua script; single-threaded Redis |
| **FastAPI  Client** | Immediate | Client receives `200 OK` the moment Redis accepts |
| **Redis  PostgreSQL** | Eventual (brief) | Background task writes asynchronously after response |
| **PostgreSQL (records)** | Strong (ACID) | Full ACID transactions on the final bid record |

### Winner Determination Sequence

```mermaid
sequenceDiagram
    participant Scheduler
    participant Redis
    participant DB as PostgreSQL
    participant NS as Notification Service
    participant Clients

    Scheduler->>Redis: HSET auction:{id} status CLOSED
    Redis-->>Scheduler: OK (all new bids now return -1)
    Scheduler->>Redis: HGET highest_bid, highest_bidder
    Redis-->>Scheduler: $810, user_B_id
    Scheduler->>DB: UPDATE auctions SET status=CLOSED, winner_id=user_B, winning_bid_amount=810
    DB-->>Scheduler: OK
    Scheduler->>NS: Emit AUCTION_CLOSED event
    NS->>Clients: Push AUCTION_CLOSED via WebSocket
```

### Auction Lifecycle

```mermaid
stateDiagram-v2
    [*] --> PENDING : Auction created\nPOST /auctions
    PENDING --> ACTIVE : Redis seeded with base_price\nauction status = ACTIVE
    ACTIVE --> ACTIVE : Bids accepted\nhighest_bid updated in Redis
    ACTIVE --> CLOSED : Scheduler fires at end_time\nclose_auction called
    CLOSED --> [*] : Winner written to DB\nAUCTION_CLOSED event broadcast
```
