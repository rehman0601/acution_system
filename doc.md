# Problem Statement 92: Auction / Bidding System

**Student:** Khan Rehman
**Theme:** Real-Time Systems / Transaction Systems

---

## Objective

Design and build an online auction system where users can place bids on items in real time. The system should ensure fairness, handle concurrent bids, and determine winners accurately when the auction ends. The goal is to understand concurrency control, real-time updates, and consistency in competitive environments.

---

## Scenario

Multiple users participate in an online auction for a product. Bids are placed continuously, often at the last moment. The system must ensure that the highest valid bid wins and that no race conditions or inconsistencies occur.

---

## Features to Build

| Feature | Description |
|---|---|
| **Auction Creation System** | Allow sellers to create auctions with start time, end time, and base price. |
| **Real-Time Bidding Engine** | Accept bids from users and update the highest bid instantly. |
| **Bid Validation System** | Ensure that each new bid is higher than the current highest bid. |
| **Winner Determination Logic** | Identify the highest bidder when the auction ends. |
| **Real-Time Update System** | Notify all participants about new bids and status changes. |

---

## Functional Requirements

| Requirement | Implementation |
|---|---|
| **Create Auction** | Sellers should be able to list items for auction. | 
| **Place Bids** | Users should submit bids during the auction period. |
| **Validate Bids** | System should reject invalid or lower bids. |
| **Close Auction** | Determine winner after auction ends. |

---

## Non-Functional Requirements

| Requirement | How It Is Met |
|---|---|
| **Low Latency** | Bids validated via Redis in-memory store  no DB write on the hot path. Response time < 10ms. |
| **High Consistency** | Atomic Lua script in Redis ensures the highest bid is always accurate, even under concurrency. |
| **Scalability** | Stateless FastAPI workers scale horizontally. Redis and PostgreSQL scale independently. |
| **Reliability** | Every accepted bid is durably written to PostgreSQL via an async background task. |

---

## Constraints

| Constraint | Design Response |
|---|---|
| **Concurrent Bidding** | Redis single-threaded Lua script serialises all bid validations  zero race conditions regardless of load. |
| **Last-Moment Bids** | All bids hit the same Redis atomic path; uniform < 10ms response time means no user has a timing advantage. |
| **Fairness Requirements** | Server-side timestamping (not client clocks) orders bids. WebSocket sync ensures all bidders see the same live price. |

---

## Student Tasks

### 1. Design Bidding Logic
Bids are processed in two phases:
- **Fast-path**  Redis Lua script atomically checks `auction.status == ACTIVE`, compares `bid_amount > highest_bid`, and updates Redis if valid. Client receives `200 OK` immediately.
- **Slow-path**  A non-blocking `BackgroundTask` writes the accepted bid to the database and broadcasts a WebSocket event to all subscribers.

### 2. Design Concurrency Control
A Redis Lua script executed via `EVAL` runs atomically inside Redis's single-threaded engine. No two concurrent bids can interleave reads and writes  the check-compare-update cycle is a single indivisible operation. Full Lua script is documented in `System_Design_Auction_System.md` under Deliverable 5.

### 3. Design Auction Lifecycle
Three states: `PENDING`  `ACTIVE`  `CLOSED`.
- **PENDING:** Auction created in DB; not yet seeded in Redis.
- **ACTIVE:** Redis hash seeded with `base_price`; bids accepted.
- **CLOSED:** Scheduler fires at `end_time`; Redis status set to `CLOSED`; winner written to DB; event broadcast to all clients.

### 4. Design Notification System
A `ConnectionManager` maintains an in-memory registry of `auction_id  [WebSocket connections]`. When a bid is accepted, `save_bid_and_notify_async()` runs as a background task, writes to the DB, then calls `manager.broadcast(auction_id, message)` to push a JSON event to every connected WebSocket client for that auction.

---

## Questions & Answers

### Q1: How will the system handle simultaneous bids?

All bid validation runs through a **Redis Lua script** executed atomically via `EVAL`. Redis is single-threaded  even if 1,000 users submit bids at the exact same millisecond, Redis serialises them one by one:

```
T=0ms   [User A: $800]  [User B: $810]  [User C: $805]  ...

Redis processes sequentially:
  1. User B ($810)  current highest $750  ACCEPTED  highest_bid = $810
  2. User A ($800)  current highest $810  REJECTED (too low)
  3. User C ($805)  current highest $810  REJECTED (too low)

Result: Exactly one winner. Zero race conditions.
```

### Q2: How will fairness be ensured in last-second bidding?

- **Server-side timestamping:** Bid ordering is determined by arrival time at the API server, not the client's local clock (which could be manipulated or out of sync).
- **Uniform response time:** The fast-path uses Redis only  no DB lock contention. Every user receives a response in under 10ms. No user gains a technical timing advantage.
- **Synchronised price display:** WebSocket broadcasts immediately propagate the new `highest_bid` to all connected clients simultaneously, ensuring all bidders react to the same up-to-date price.

### Q3: How will the system determine the winner reliably?

1. A **Scheduler Service** continuously monitors the `end_time` of all `ACTIVE` auctions.
2. At `end_time`, it calls `close_auction(auction_id)`, which atomically sets `status = CLOSED` in Redis  all subsequent bids are instantly rejected with `400`.
3. The final `highest_bid` and `highest_bidder` are read from Redis.
4. These values are persisted to the `auctions` table in PostgreSQL (`winner_id`, `winning_bid_amount`, `status = CLOSED`).
5. An `AUCTION_CLOSED` event is broadcast via WebSocket to all subscribers, announcing the winner.

---

## Deliverables

The full technical designs for all 5 deliverables are documented in:

 **[System_Design_Auction_System.md](./System_Design_Auction_System.md)**

| # | Deliverable |
|---|---|
| 1 | Architecture Diagram |
| 2 | Bidding Flow Design |
| 3 | Data Model Design |
| 4 | API Design |
| 5 | Consistency Strategy |
