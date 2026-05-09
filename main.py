from fastapi import FastAPI, Depends, HTTPException, BackgroundTasks, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session
import asyncio
from typing import Dict, List
from datetime import datetime, timedelta

import models
from database import engine, SessionLocal
import redis_client
from pydantic import BaseModel

models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="Auction / Bidding System")

# WebSocket Connection Manager
class ConnectionManager:
    def __init__(self):
        # Maps auction_id to a list of active websocket connections
        self.active_connections: Dict[str, List[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, auction_id: str):
        await websocket.accept()
        if auction_id not in self.active_connections:
            self.active_connections[auction_id] = []
        self.active_connections[auction_id].append(websocket)

    def disconnect(self, websocket: WebSocket, auction_id: str):
        if auction_id in self.active_connections:
            self.active_connections[auction_id].remove(websocket)

    async def broadcast(self, auction_id: str, message: dict):
        if auction_id in self.active_connections:
            for connection in self.active_connections[auction_id]:
                await connection.send_json(message)

manager = ConnectionManager()

# Dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Pydantic Schemas
class AuctionCreate(BaseModel):
    title: str
    base_price: float
    duration_minutes: int

class BidCreate(BaseModel):
    user_id: str
    bid_amount: float

class UserCreate(BaseModel):
    name: str
    email: str

@app.post("/users")
def create_user(user: UserCreate, db: Session = Depends(get_db)):
    db_user = models.User(name=user.name, email=user.email)
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user

@app.post("/auctions")
async def create_auction(auction: AuctionCreate, db: Session = Depends(get_db)):
    end_time = datetime.utcnow() + timedelta(minutes=auction.duration_minutes)
    
    db_auction = models.Auction(
        title=auction.title,
        base_price=auction.base_price,
        end_time=end_time,
        status="ACTIVE"
    )
    db.add(db_auction)
    db.commit()
    db.refresh(db_auction)
    
    # Register in Redis Cache
    await redis_client.register_auction(db_auction.id, auction.base_price)
    
    return db_auction

@app.get("/auctions/{auction_id}")
async def get_auction(auction_id: str, db: Session = Depends(get_db)):
    auction = db.query(models.Auction).filter(models.Auction.id == auction_id).first()
    if not auction:
        raise HTTPException(status_code=404, detail="Auction not found")
        
    # Get current highest bid from Redis for extremely fast read
    current_highest = await redis_client.redis_db.hget(f"auction:{auction_id}", "highest_bid")
    
    return {
        "id": auction.id,
        "title": auction.title,
        "base_price": auction.base_price,
        "status": auction.status,
        "current_highest_bid": float(current_highest) if current_highest else auction.base_price
    }

def save_bid_and_notify_async(auction_id: str, user_id: str, bid_amount: float):
    """
    Simulates the slow-path (e.g. Kafka Consumer).
    This function saves to PostgreSQL (SQLite here) and broadcasts via WebSockets.
    """
    # 1. Save to Database
    db = SessionLocal()
    try:
        new_bid = models.Bid(auction_id=auction_id, user_id=user_id, bid_amount=bid_amount, status="ACCEPTED")
        db.add(new_bid)
        db.commit()
    finally:
        db.close()
        
    # 2. Push Notification
    message = {
        "event": "NEW_HIGHEST_BID",
        "auction_id": auction_id,
        "bid_amount": bid_amount,
        "user_id": user_id,
        "timestamp": datetime.utcnow().isoformat()
    }
    
    # Broadcast must run in the event loop
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(manager.broadcast(auction_id, message))
    except RuntimeError:
        asyncio.run(manager.broadcast(auction_id, message))

@app.post("/auctions/{auction_id}/bids")
async def place_bid(auction_id: str, bid: BidCreate, background_tasks: BackgroundTasks):
    """
    Fast-path for placing a bid. Atomically validates via Redis Lua Script.
    """
    result = await redis_client.place_bid_atomic(auction_id, bid.user_id, bid.bid_amount)
    
    if result == -1:
        raise HTTPException(status_code=400, detail="Auction is closed or does not exist")
    elif result == 0:
        raise HTTPException(status_code=400, detail="Bid amount must be strictly higher than the current highest bid")
    elif result == 1:
        # Success! Dispatch to background tasks for DB writing & Notifications (Slow-path)
        background_tasks.add_task(save_bid_and_notify_async, auction_id, bid.user_id, bid.bid_amount)
        return {"status": "SUCCESS", "message": "Bid accepted"}

@app.websocket("/ws/auctions/{auction_id}/stream")
async def websocket_endpoint(websocket: WebSocket, auction_id: str):
    await manager.connect(websocket, auction_id)
    try:
        while True:
            # Keep connection open, waiting for messages if any
            data = await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket, auction_id)
