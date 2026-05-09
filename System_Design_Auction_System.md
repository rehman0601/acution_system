# Auction / Bidding System Design

This document outlines the system design for a real-time online auction platform, addressing concurrency control, low latency, high consistency, and fairness.

## 1. Architecture Diagram

The system follows a microservices-oriented architecture to ensure high availability and scalability.

```mermaid
graph TD
    Client[Client Apps - Web/Mobile]
    AG[API Gateway / Load Balancer]
    BS[Bidding Service]
    AS[Auction Service]
    NS[Notification Service - WebSockets]
    Redis[(Redis - Fast In-Memory Cache)]
    DB[(PostgreSQL - Persistent DB)]
    Kafka[Kafka / Message Broker]
    Cron[Scheduler Service]

    Client -->|REST / HTTP| AG
    Client -->|WebSockets| NS
    AG --> AS
    AG --> BS
    
    BS -->|1. Validate & Update| Redis
    BS -->|2. Publish Event| Kafka
    
    Kafka -->|Consume Event| DB
    Kafka -->|Consume Event| NS
    
    AS --> DB
    Cron -->|Close Auction| BS
```

### Components
*   **API Gateway:** Routes incoming requests, handles authentication, rate-limiting, and fair timestamping.
*   **Auction Service:** Manages the lifecycle of auctions (creation, updating, fetching details).
*   **Bidding Service:** Core engine for processing bids. It requires extreme low latency and high consistency.
*   **Redis (In-Memory Cache):** Used for holding the current highest bid for each active auction. This enables blazing-fast validation of new bids.
*   **Message Broker (Kafka):** Decouples the fast path (validating bids) from the slow path (saving to disk, sending notifications).
*   **PostgreSQL:** Source of truth for durable storage of all historical data and user accounts.
*   **Notification Service:** Pushes real-time bid updates to connected clients using WebSockets.
*   **Scheduler Service:** Triggers the auction closing process exactly at the end time.

---

## 2. Bidding Flow Design

To meet the requirement of **low latency** while ensuring **consistency**, the bidding process is split into a synchronous fast-path and an asynchronous slow-path.

1.  **Bid Submission:** User submits a bid via the API.
2.  **Atomic Validation (Fast-Path):** The Bidding Service receives the request and executes a **Lua Script** on Redis. 
    *   The script checks if the auction is active.
    *   It compares the new bid amount against the current highest bid stored in Redis.
    *   If the new bid is higher, it updates the highest bid and bidder ID in Redis and returns `SUCCESS`.
    *   If lower or invalid, it returns `REJECTED`.
    *   *Why Lua?* Lua scripts in Redis are executed atomically. No other script or Redis command will be executed while a script is running, perfectly preventing race conditions.
3.  **Event Publishing:** If successful, the Bidding Service publishes a `BidAcceptedEvent` to Kafka and immediately responds `200 OK` to the user.
4.  **Asynchronous Processing (Slow-Path):**
    *   **Persistence:** A database consumer reads the event from Kafka and safely writes the bid record into PostgreSQL.
    *   **Notification:** The Notification Service reads the same event and broadcasts the new highest bid to all users viewing the auction via WebSockets.

---

## 3. Data Model Design

We use a Relational Database (PostgreSQL) for structured, ACID-compliant storage.

### `Users` Table
| Column Name | Type | Description |
| :--- | :--- | :--- |
| `user_id` | UUID (PK) | Unique identifier for the user |
| `name` | VARCHAR | User's full name |
| `email` | VARCHAR | User's email address |

### `Auctions` Table
| Column Name | Type | Description |
| :--- | :--- | :--- |
| `auction_id` | UUID (PK) | Unique identifier for the auction |
| `seller_id` | UUID (FK) | References `Users(user_id)` |
| `title` | VARCHAR | Item name |
| `base_price` | DECIMAL | Starting price of the item |
| `start_time` | TIMESTAMP | When bidding opens |
| `end_time` | TIMESTAMP | When bidding closes |
| `status` | ENUM | `PENDING`, `ACTIVE`, `CLOSED` |
| `winner_id` | UUID (FK) | Nullable until closed. References `Users(user_id)` |
| `winning_bid_amount` | DECIMAL | Final winning amount |

### `Bids` Table
| Column Name | Type | Description |
| :--- | :--- | :--- |
| `bid_id` | UUID (PK) | Unique identifier for the bid |
| `auction_id` | UUID (FK) | References `Auctions(auction_id)` |
| `user_id` | UUID (FK) | References `Users(user_id)` |
| `bid_amount` | DECIMAL | Amount placed |
| `bid_time` | TIMESTAMP | Exact time bid was processed |
| `status` | ENUM | `ACCEPTED`, `REJECTED` |

---

## 4. API Design

### REST API Endpoints

1.  **Create Auction**
    *   `POST /api/v1/auctions`
    *   **Payload:** `{ "title": "Vintage Watch", "base_price": 100.00, "start_time": "2026-06-01T10:00:00Z", "end_time": "2026-06-05T10:00:00Z" }`
2.  **Get Auction Details**
    *   `GET /api/v1/auctions/{auction_id}`
    *   **Response:** Returns auction metadata and current highest bid.
3.  **Place Bid**
    *   `POST /api/v1/auctions/{auction_id}/bids`
    *   **Payload:** `{ "user_id": "u123", "bid_amount": 150.00 }`
    *   **Response:** `200 OK` (Accepted) or `400 Bad Request` (Bid too low).
4.  **Get Bid History**
    *   `GET /api/v1/auctions/{auction_id}/bids`

### Real-Time API (WebSocket)

*   **Connect & Subscribe:** `wss://api.example.com/auctions/{auction_id}/stream`
*   **Server pushes event:** `{ "event": "NEW_HIGHEST_BID", "bid_amount": 150.00, "user_id": "u123", "timestamp": "2026-05-09T13:10:05Z" }`

---

## 5. Consistency Strategy & Core Questions

### How will the system handle simultaneous bids?
The system relies on **Redis Lua scripting** for concurrency control. Because Redis executes commands sequentially in a single thread, atomic Lua scripts guarantee that if multiple users submit a bid at the exact same millisecond, Redis will process them one by one. The first bid processed that is higher than the current price will be accepted and update the state. The subsequent bids will then be evaluated against this *new* highest price and appropriately rejected if they are no longer high enough. 

### How will fairness be ensured in last-second bidding?
*   **Time-Ordering:** Bids are ordered by the timestamp at which they hit the API Gateway / Bidding Service, not the client's local device time (which can be manipulated or out of sync).
*   **Low Latency Bidding:** By deferring database writes to Kafka and using Redis for validation, the system avoids database locks slowing down responses. Every user experiences a uniform, extremely fast response time (e.g., < 10ms), giving no technical advantage to any specific user.
*   **Real-time synchronization:** WebSockets guarantee that all users see the "current price" update simultaneously, allowing them to react with counter-bids fairly.

### How will the system determine the winner reliably?
A distributed Scheduler Service (like Quartz or a Kubernetes CronJob) monitors auction end times. 
1.  Exactly at `end_time`, the Scheduler signals the Bidding Service.
2.  The Bidding Service executes a final Redis command to flag the auction cache as `CLOSED`, immediately rejecting any further incoming bids.
3.  The final highest bid and `user_id` are read from Redis.
4.  This final state is written authoritatively to the PostgreSQL `Auctions` table (setting `status = CLOSED`, `winner_id`, and `winning_bid_amount`).
5.  A `AuctionClosedEvent` is fired to notify all connected clients of the winner.
